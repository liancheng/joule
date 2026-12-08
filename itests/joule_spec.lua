local repo = vim.uv.cwd()
local K = vim.lsp.protocol.SymbolKind

---@type vim.lsp.ClientConfig
local lsp_config = {
  cmd = { "uv", "run", "--frozen", "--project", repo, "joule", "serve" },
  filetypes = { "jsonnet" },
  root_markers = { ".git" },
}

---@param line integer
---@param character integer
---@return lsp.Position
local function at(line, character)
  return { line = line, character = character }
end

---@param start lsp.Position
---@param stop lsp.Position
---@return lsp.Range
local function span(start, stop)
  return { start = start, ["end"] = stop }
end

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

  it("attaches to a Jsonnet file", function()
    local client = open("main.jsonnet", "{ a: 1 }")

    assert.are.equal("jsonnet", vim.bo.filetype)
    assert.are.equal(workspace, client.root_dir)
    assert.is_truthy(client.server_capabilities.documentSymbolProvider)
  end)

  it("serves document symbols", function()
    local client = open(
      "main.jsonnet",
      [[
      local x = 1;
      { a: x }
      ]]
    )

    local response = client:request_sync("textDocument/documentSymbol", {
      textDocument = vim.lsp.util.make_text_document_params(0),
    }, 5000, 0)

    assert(response, "Joule did not answer the request")
    assert.is_nil(response.err)
    assert.are.same({
      {
        name = "x",
        kind = K.Variable,
        range = span(at(0, 6), at(0, 11)),
        selectionRange = span(at(0, 6), at(0, 7)),
      },
      {
        name = "a",
        kind = K.Field,
        range = span(at(1, 2), at(1, 6)),
        selectionRange = span(at(1, 2), at(1, 3)),
      },
    }, response.result)
  end)

  it("serves folding ranges", function()
    local client = open(
      "main.jsonnet",
      [[
      {
        a: [
          1,
        ],
      }
      ]]
    )

    local response = client:request_sync("textDocument/foldingRange", {
      textDocument = vim.lsp.util.make_text_document_params(0),
    }, 5000, 0)

    assert(response, "Joule did not answer the request")
    assert.is_nil(response.err)
    assert.are.same({
      {
        startLine = 1,
        startCharacter = 5,
        endLine = 3,
        endCharacter = 3,
      },
      {
        startLine = 0,
        startCharacter = 0,
        endLine = 4,
        endCharacter = 1,
      },
    }, response.result)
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
