-- Helpers that the Python integration tests call through pynvim, for example
-- `nvim.lua.joule_itest.wait_indexed(timeout)`.
--
-- Only plain data crosses the RPC boundary: numbers, strings, lists, and tables.
-- Lua objects, such as LSP clients and callbacks, stay in this module.

local M = {}

-- The tokens of the progress reports that ended.
local ended_progress = {}

--- Configures and enables Joule.
---
--- Before Joule starts, record the tokens of the progress reports that end. Joule
--- ends the progress of a folder only after its import index is complete. If the
--- recording started later, a test could miss an early end.
---
---@param cmd string[] The command that starts Joule.
function M.setup(cmd)
  vim.api.nvim_create_autocmd("LspProgress", {
    pattern = "end",
    callback = function(event)
      ended_progress[event.data.params.token] = true
    end,
  })

  vim.lsp.config("joule", {
    cmd = cmd,
    filetypes = { "jsonnet" },
    root_markers = { ".git" },
  })

  vim.lsp.enable("joule")
end

---@param bufnr integer
---@return vim.lsp.Client?
local function client_of(bufnr)
  return vim.lsp.get_clients({ bufnr = bufnr, name = "joule" })[1]
end

--- Waits until Joule attached to the buffer and completed its initialization.
---
---@param bufnr integer
---@param timeout integer In milliseconds.
---@return boolean
function M.wait_attached(bufnr, timeout)
  return vim.wait(timeout, function()
    local client = client_of(bufnr)
    return client ~= nil and client.initialized == true
  end, 50)
end

--- Waits until Joule ended the progress of an import index.
---
--- Match the token by its prefix. Neovim makes the URI of the workspace folder, and
--- its encoding can be different from the URI that the test makes.
---
---@param timeout integer In milliseconds.
---@return boolean
function M.wait_indexed(timeout)
  return vim.wait(timeout, function()
    for token in pairs(ended_progress) do
      if vim.startswith(token, "joule/import-index/") then
        return true
      end
    end
    return false
  end, 50)
end

--- Sends an LSP request to Joule, and returns the result.
---
--- An error response or a timeout raises an error.
---
---@param bufnr integer
---@param method string
---@param params table
---@param timeout integer In milliseconds.
---@return any
function M.request(bufnr, method, params, timeout)
  local client = assert(client_of(bufnr), "Joule is not attached")
  local response, err = client:request_sync(method, params, timeout, bufnr)

  if response == nil then
    error(err)
  elseif response.err ~= nil then
    error(vim.inspect(response.err))
  else
    return response.result
  end
end

return M
