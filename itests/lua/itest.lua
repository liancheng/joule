---A helper Lua module for interating with Neovim in Python integration tests.
---
---For simplicity, this module has the following assumption about the integration tests:
--- * There is at most one Joule server launched by Neovim, shared by all buffers.
--- * There is at most one workspace folder.
local M = {}

---Tracks the index building progress.
---@class Progress
---
---@field percentages integer[]
---@field ended boolean

---@alias ProgressToken string
---@type table<ProgressToken, Progress>
local tracked_progress = {}

---Configures and enables Joule with progress tracking.
---
---@param cmd string[] The command that starts Joule.
function M.setup(cmd)
  vim.api.nvim_create_autocmd("LspProgress", {
    pattern = "begin",
    callback = function(event)
      local data = event.data --[[@as vim.event.lspprogress.data]]
      ---@type Progress
      tracked_progress[data.params.token] = { percentages = {}, ended = false }
    end,
  })

  vim.api.nvim_create_autocmd("LspProgress", {
    pattern = "report",
    callback = function(event)
      local data = event.data --[[@as vim.event.lspprogress.data]]
      local report = data.params.value --[[@as lsp.WorkDoneProgressReport]]
      local percentages = tracked_progress[data.params.token].percentages
      table.insert(percentages, report.percentage)
    end,
  })

  vim.api.nvim_create_autocmd("LspProgress", {
    pattern = "end",
    callback = function(event)
      local data = event.data --[[@as vim.event.lspprogress.data]]
      tracked_progress[data.params.token].ended = true
    end,
  })

  vim.lsp.config("joule", {
    cmd = cmd,
    filetypes = { "jsonnet" },
    root_markers = { "__ROOT__" },
  })

  vim.lsp.enable("joule")
end

---@return vim.lsp.Client?
local function get_client()
  return vim.lsp.get_clients({ name = "joule" })[1]
end

---Waits until Joule attached to the buffer and completed its initialization.
---
---@param timeout integer In milliseconds, defaults to 20,000.
---@return boolean
function M.wait_attached(timeout)
  timeout = timeout or 20000
  return vim.wait(timeout, function()
    local client = get_client()
    return client ~= nil and client.initialized == true
  end, 50)
end

---Waits until Joule ended the progress of building the import index.
---
---@param timeout integer In milliseconds, defaults to 20,000.
---@return boolean
function M.wait_indexed(timeout)
  timeout = timeout or 20000
  return vim.wait(timeout, function()
    for token, progress in pairs(tracked_progress) do
      if vim.startswith(token, "joule/import-index/") then
        return progress.ended
      end
    end
    return false
  end, 50)
end

---Returns reported progress percentages.
---
---@return integer[]?
function M.reported_percentages()
  assert(vim.tbl_count(tracked_progress) <= 1, "More than one progress tracked.")
  for _, progress in pairs(tracked_progress) do
    return progress.percentages
  end
  return nil
end

---Sends an LSP request to Joule, and returns the result.
---
---An error response or a timeout raises an error.
---
---@param method string
---@param params table
---@param timeout integer In milliseconds, defaults to 20,000.
---@return any
function M.request(method, params, timeout)
  timeout = timeout or 20000
  local client = assert(get_client(), "Joule is not attached")
  local response, err = client:request_sync(method, params, timeout)

  if response == nil then
    error(err)
  elseif response.err ~= nil then
    error(vim.inspect(response.err))
  else
    return response.result
  end
end

return M
