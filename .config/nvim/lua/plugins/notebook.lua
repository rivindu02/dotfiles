return {
	{
		"GCBallesteros/jupytext.nvim",
		lazy = false, -- must load before a .ipynb opens
		opts = {
			style = "percent",
			output_extension = "py",
			force_ft = "python",
		},
		keys = {
			{
				"<leader>nv",
				function()
					vim.cmd("write")
					vim.fn.system({ "tmux", "split-window", "-h",
					-- No --page: less prints image escape codes as text. Scroll with tmux copy mode.
					"euporie-preview " .. vim.fn.shellescape(vim.fn.expand("%:p"))
					.. "; printf 'Press Enter to close'; read _" })
				end,
				desc = "Notebook: preview (tmux split)",
			},
			{
				"<leader>ne",
				function()
					vim.cmd("write")
					vim.fn.system({ "tmux", "new-window", "-n", "nb",
					"euporie-notebook --edit-mode vi " .. vim.fn.shellescape(vim.fn.expand("%:p")) })
				end,
				desc = "Notebook: open in euporie (tmux window)",
			},
		},
	},
}
