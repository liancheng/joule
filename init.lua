vim.lsp.config["joule"] = {
  cmd = { "joule", "serve" },
  filetypes = { "jsonnet" },
  root_markers = { "vendor", "jsonnetfile.json", ".git" },
  capabilities = {
    workspace = {
      didChangeConfiguration = {
        dynamicRegistration = true,
      },
      didChangeWatchedFiles = {
        dynamicRegistration = true,
      },
    },
  },
  settings = {
    sources = {
      exclude = { ".*", ".*/" },
      extensions = { "jsonnet", "libsonnet", "jsonnet.TEMPLATE" },
      jpaths = { ".", "vendor/", "test/vendor/" },
    },
  },
}

vim.lsp.enable("joule", true)
vim.lsp.inlay_hint.enable(true)
vim.lsp.log.set_level("TRACE")
