local repo = vim.uv.cwd()

---@type vim.lsp.ClientConfig
local lsp_config = {
  cmd = { "uv", "run", "--frozen", "--project", repo, "joule", "serve" },
  filetypes = { "jsonnet" },
  root_markers = { ".git" },
}

describe("joule", function()
  local workspace

  ---@param name string
  ---@param content string
  ---@return vim.lsp.Client
  local function open(name, content)
    local path = workspace .. "/" .. name
    local text = vim.text.indent(0, content)
    vim.fn.writefile(vim.split(text, "\n"), path)
    vim.cmd.edit(path)

    local client
    local attached = vim.wait(20000, function()
      client = vim.lsp.get_clients({ bufnr = 0, name = "joule" })[1]
      return client ~= nil and client.initialized == true
    end, 100)

    assert(attached, "Joule did not attach to the buffer")
    return client
  end

  before_each(function()
    -- Resolve the symlinks, for example `/var` to `/private/var` on macOS. Neovim
    -- reports the root directory with the real path.
    local tmp = vim.fn.tempname()
    vim.fn.mkdir(tmp .. "/.git", "p")
    workspace = assert(vim.uv.fs_realpath(tmp))

    vim.lsp.config("joule", lsp_config)
    vim.lsp.enable("joule")
  end)

  after_each(function()
    for _, client in ipairs(vim.lsp.get_clients({ name = "joule" })) do
      client:stop()
    end

    -- Neovim removes a client only after its process exits.
    local stopped = vim.wait(5000, function()
      return #vim.lsp.get_clients({ name = "joule" }) == 0
    end, 50)

    assert(stopped, "Joule did not stop")
    vim.cmd("silent! %bwipeout!")
    vim.fn.delete(workspace, "rf")
  end)

  it("reports the progress of the workspace load", function()
    local client = open("main.jsonnet", "{ a: 1 }")
    -- Neovim names the workspace folder with its root path.
    local folder = workspace

    -- Each entry is the `value` of a `$/progress` message, in the order that Neovim
    -- received them.
    local values = {}

    local function count_ends()
      local count = 0
      for _, value in ipairs(values) do
        if value.kind == "end" then
          count = count + 1
        end
      end
      return count
    end

    local received = vim.wait(10000, function()
      while true do
        local params = client.progress:pop()
        if params == nil then
          break
        elseif type(params.value) == "table" then
          table.insert(values, params.value)
        end
      end

      return count_ends() == 2
    end, 50)

    assert(received, "Joule did not report the end of both progress tokens")
    assert.are.same({
      { kind = "begin", title = "Discovering Jsonnet sources: " .. folder },
      { kind = "end", title = "Discovering Jsonnet sources: " .. folder },
      { kind = "begin", title = "Building import index: " .. folder, percentage = 0 },
      {
        kind = "report",
        title = "Building import index: " .. folder,
        percentage = 100,
        message = "1/1 files",
      },
      { kind = "end", title = "Building import index: " .. folder },
    }, values)
  end)
end)
