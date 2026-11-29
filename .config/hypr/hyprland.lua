-- Hyprland Lua Config
-- Based on official example + personal config
-- https://wiki.hypr.land/Configuring/Start/

require("monitors")
require("workspaces")

-- Keep 1-5 around so waybar's ext/workspaces always shows them
for i = 1, 5 do
    hl.workspace_rule({ workspace = tostring(i), persistent = true })
end

-- Load plugins before hl.config() so their config keys are registered.
-- hyprpm reload inside hl.on("hyprland.start") fires AFTER the full config is
-- parsed, causing "unknown config key" errors for plugin.* keys on cold boot.
-- os.execute("hyprctl plugin load /var/cache/hyprpm/rivindu02/hyprtasking/hyprtasking.so 2>/dev/null")


---------------------
---- MY PROGRAMS ----
---------------------

local terminal    = "ghostty"
local fileManager = "ghostty -e yazi"
local browser     = os.getenv("HOME") .. "/.local/bin/default-browser"


-------------------
---- AUTOSTART ----
-------------------

-- monitor.added also fires for outputs present at startup; autostart already covers those
local config_loaded_at = os.time()

hl.on("hyprland.start", function()
    hl.exec_cmd("sh ~/.config/scripts/apply-desktop-theme.sh")
    -- awww-daemon runs in the foreground, so `daemon && img` would never set the image
    hl.exec_cmd("awww-daemon & sleep 0.5; awww img \"$(~/.config/scripts/get-wallpaper.sh)\" --transition-type none")
    hl.exec_cmd("sleep 0.5 && hyprctl setcursor Bibata-Modern-Classic 24")
    hl.exec_cmd("waybar")
    hl.exec_cmd("systemctl --user start swaync")
    hl.exec_cmd("nm-applet --indicator")
    hl.exec_cmd("wl-paste --type text --watch ~/.config/scripts/cliphist-secure-store.sh text")
    hl.exec_cmd("wl-paste --type image --watch ~/.config/scripts/cliphist-secure-store.sh image")
    hl.exec_cmd("blueman-applet")
    hl.exec_cmd("~/.config/scripts/gcal-notify.sh")
    -- Refresh once swaync is up; swaync-weather.timer handles the 30-min updates
    hl.exec_cmd("sleep 5 && systemctl --user start swaync-weather.service")
    -- Use one systemd-owned daemon; manual service restarts must replace it too.
    hl.exec_cmd("systemctl --user import-environment WAYLAND_DISPLAY HYPRLAND_INSTANCE_SIGNATURE XDG_CURRENT_DESKTOP && systemctl --user start hypridle.service")
    hl.exec_cmd("systemctl --user start hyprpolkitagent")
    hl.exec_cmd("~/.config/scripts/battery-warn.sh")
    hl.exec_cmd("qs -c overview")

end)

-- Re-apply wallpaper and reload quickshell when a monitor is hotplugged
hl.on("monitor.added", function(monitor)
    if os.time() - config_loaded_at < 10 then return end
    -- awww-daemon doesn't detect hotplugged outputs; restart it so it
    -- registers all currently connected monitors, then re-apply wallpaper.
    -- Wait 2 s first: a new output is often modeset twice while it settles.
    hl.exec_cmd("sleep 2; awww kill 2>/dev/null; sleep 0.5; awww-daemon & sleep 1; awww img \"$(~/.config/scripts/get-wallpaper.sh)\" --transition-type none")
    -- Waybar doesn't always add a bar for a hotplugged output; SIGUSR2 reloads it on all outputs
    hl.exec_cmd("sleep 2 && pkill -SIGUSR2 waybar")
    -- Reload quickshell so Variants picks up the new screen
    hl.exec_cmd("sleep 2 && qs msg -c overview reload")
end)


-------------------------------
---- ENVIRONMENT VARIABLES ----
-------------------------------

hl.env("XCURSOR_THEME", "Bibata-Modern-Classic")
hl.env("XCURSOR_SIZE", "24")
hl.env("HYPRCURSOR_SIZE", "24")
hl.env("QT_QPA_PLATFORM", "wayland")
-- Qt 5 and Qt 6 both have GTK integration installed; share GTK colors/fonts/icons.
hl.env("QT_QPA_PLATFORMTHEME", "gtk3")
hl.env("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")
hl.env("GTK_THEME", "Gruvbox-Material-Dark")
-- Keep compositor blur with current GTK; avoid holding old GTK packages.
hl.env("GDK_WAYLAND_DISABLE", "ext_background_effect_manager_v1")
hl.env("GDK_BACKEND", "wayland,x11")
hl.env("NIXOS_OZONE_WL", "1")
hl.env("MOZ_ENABLE_WAYLAND", "1")
hl.env("GTK_CSD", "0")
hl.env("QT_WAYLAND_DISABLE_WINDOWDECORATION", "1")
hl.env("XDG_CURRENT_DESKTOP", "Hyprland")
hl.env("BROWSER", browser)
hl.env("XDG_SESSION_TYPE", "wayland")
hl.env("XDG_SESSION_DESKTOP", "Hyprland")
hl.env("ELECTRON_OZONE_PLATFORM_HINT", "wayland")
hl.env("CLIPHIST_MAX_ITEMS", "50")
hl.env("DOCKER_HOST", "unix:///run/user/1001/podman/podman.sock") -- Docker clients (lazydocker) talk to Podman


-----------------------
---- LOOK AND FEEL ----
-----------------------

hl.config({
    general = {
        gaps_in  = 4,
        gaps_out = 6,

        border_size = 2,

        col = {
            active_border   = { colors = {"rgba(33ccffee)", "rgba(00ff99ee)"}, angle = 45 },
            inactive_border = "rgba(595959aa)",
        },

        resize_on_border = true,
        allow_tearing    = false,
        layout           = "dwindle",
    },

	cursor = {
		no_warps = false,  -- test this first
		enable_hyprcursor = true,
	},

    decoration = {
        rounding       = 2,
        rounding_power = 2,

        active_opacity   = 1.0,
        inactive_opacity = 1.0,

        dim_inactive = true,
        dim_strength = 0.2,
        dim_special  = 0.15,
        dim_around   = 0.25,

        shadow = {
            enabled      = true,
            range        = 4,
            render_power = 3,
            color        = 0xee1a1a1a,
        },

        blur = {
            enabled  = true,
            size     = 3,
            passes   = 1,
            vibrancy = 0.1696,
        },
    },

    animations = {
        enabled = true,
    },

    dwindle = {
        preserve_split = true,
    },

    master = {
        new_status = "master",
    },

    misc = {
        disable_hyprland_logo    = true,
        disable_splash_rendering = true,
        background_color         = 0x000000,
        animate_manual_resizes   = false,
        vrr                      = 1,
        -- Let a fresh hyprlock take over if the running one dies or hangs.
        allow_session_lock_restore = true,
    },

    render = {
        -- Hyprland 0.57: Chromium fullscreen can trigger HDR modesets and brief blackouts.
        -- https://github.com/hyprwm/Hyprland/discussions/16757
        cm_auto_hdr = 0,
    },

    gestures = {
        workspace_swipe_touch   = true,
        workspace_swipe_forever = false,
    },

    input = {
        kb_layout    = "us",
        repeat_rate  = 25,
        repeat_delay = 300,
        follow_mouse = 1,
        sensitivity  = 0,

        touchpad = {
            natural_scroll = true,
            scroll_factor  = 0.2,
            tap_to_click   = true,
        },
    },

	-- plugin = {
	-- 	hyprtasking = {
	-- 		layout = "grid",
	--
	-- 		gap_size = 10,
	-- 		bg_color = 0xff26233a,
	-- 		border_size = 2,
	-- 		exit_on_hovered = false,
	-- 		warp_on_move_window = 1,
	-- 		close_overview_on_reload = false,
	--
	-- 		-- for other mouse buttons see <linux/input-event-codes.h>
	-- 		drag_button = 0x110,   -- left mouse button
	-- 		select_button = 0x111, -- right mouse button
	--
	-- 		jump = {
	-- 			enabled = false,
	-- 			label_color = 0xffffffff,
	-- 			label_background = 0x000000cc,
	-- 			label_size = 32,
	-- 		},
	--
	-- 		gestures = {
	-- 			enabled = false,
	-- 			move_fingers = false,
	-- 			move_distance = 300,
	-- 			-- open_fingers = 4,
	-- 			open_distance = 300,
	-- 			open_positive = true,
	-- 		},
	--
	-- 		grid = {
	-- 			rows = 3,
	-- 			cols = 3,
	-- 			loop = false,
	-- 			layers = 2,
	-- 			loop_layers = true,
	-- 			gaps_use_aspect_ratio = true,
	-- 		},
	--
	-- 		linear = {
	-- 			top = false,
	-- 			height = 400,
	-- 			scroll_speed = 1.0,
	-- 			blur = false,
	-- 		}
	-- 	}
	-- },
	xwayland = {
        force_zero_scaling = true,
    }
})



--------------------
---- ANIMATIONS ----
--------------------

hl.curve("easeOutQuint",   { type = "bezier", points = { {0.23, 1},    {0.32, 1}    } })
hl.curve("easeInOutCubic", { type = "bezier", points = { {0.65, 0.05}, {0.36, 1}    } })
hl.curve("linear",         { type = "bezier", points = { {0, 0},       {1, 1}       } })
hl.curve("almostLinear",   { type = "bezier", points = { {0.5, 0.5},   {0.75, 1}    } })
hl.curve("quick",          { type = "bezier", points = { {0.15, 0},    {0.1, 1}     } })

hl.animation({ leaf = "global",        enabled = true, speed = 10,   bezier = "default"       })
hl.animation({ leaf = "border",        enabled = true, speed = 5.39, bezier = "easeOutQuint"  })
hl.animation({ leaf = "windows",       enabled = true, speed = 4.79, bezier = "easeOutQuint"  })
hl.animation({ leaf = "windowsIn",     enabled = true, speed = 4.1,  bezier = "easeOutQuint", style = "popin 87%" })
hl.animation({ leaf = "windowsOut",    enabled = true, speed = 1.49, bezier = "linear",       style = "popin 87%" })
hl.animation({ leaf = "fadeIn",        enabled = true, speed = 1.73, bezier = "almostLinear"  })
hl.animation({ leaf = "fadeOut",       enabled = true, speed = 1.46, bezier = "almostLinear"  })
hl.animation({ leaf = "fade",          enabled = true, speed = 3.03, bezier = "quick"         })
hl.animation({ leaf = "layers",        enabled = true, speed = 3.81, bezier = "easeOutQuint"  })
hl.animation({ leaf = "layersIn",      enabled = true, speed = 4,    bezier = "easeOutQuint", style = "fade" })
hl.animation({ leaf = "layersOut",     enabled = true, speed = 1.5,  bezier = "linear",       style = "fade" })
hl.animation({ leaf = "fadeLayersIn",  enabled = true, speed = 1.79, bezier = "almostLinear"  })
hl.animation({ leaf = "fadeLayersOut", enabled = true, speed = 1.39, bezier = "almostLinear"  })
hl.animation({ leaf = "workspaces",    enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "workspacesIn",  enabled = true, speed = 1.21, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "workspacesOut", enabled = true, speed = 1.94, bezier = "almostLinear", style = "fade" })
hl.animation({ leaf = "zoomFactor",    enabled = true, speed = 7,    bezier = "quick"         })
hl.animation({ leaf = "borderangle",   enabled = false })


--------------------
---- DEVICE --------
--------------------

hl.device({
    name          = "usb-gaming-mouse-",
    accel_profile = "flat",
    sensitivity   = 0.0,
    scroll_factor = 1.0,
})


--------------------
---- GESTURES ------
--------------------

-- 3-finger horizontal = switch workspace
hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })

-- 3-finger down = open rofi launcher
hl.gesture({
    fingers   = 3,
    direction = "down",
    action    = function()
        hl.exec_cmd("~/.config/rofi/launchers/type-1/launcher.sh")
    end,
})

-- 4-finger up = volume up
hl.gesture({
    fingers   = 4,
    direction = "up",
    action    = function()
        hl.exec_cmd("wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+")
    end,
})

-- 4-finger down = volume down
hl.gesture({
    fingers   = 4,
    direction = "down",
    action    = function()
        hl.exec_cmd("wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-")
    end,
})


---------------------
---- KEYBINDINGS ----
---------------------

local mainMod = "SUPER"
local secondMod = "SUPER + SHIFT"

-- Ghostty runs as one process, so "[workspace 2]" exec rules miss new windows; switch first instead.
hl.bind(mainMod .. " + Q", function()
    hl.dispatch(hl.dsp.focus({ workspace = 2 }))
    hl.exec_cmd(terminal)
end)
hl.bind(mainMod .. " + B",     hl.dsp.exec_cmd(browser))
hl.bind(secondMod .. " + B",     hl.dsp.exec_cmd("brave"))

hl.bind(mainMod .. " + C",     hl.dsp.window.close())
hl.bind(mainMod .. " + E",     hl.dsp.exec_cmd(fileManager))
hl.bind(mainMod .. " + O",     hl.dsp.exec_cmd("obsidian"))
hl.bind(mainMod .. " + T",     hl.dsp.window.float({ action = "toggle" }))
hl.bind(mainMod .. " + F",   hl.dsp.window.fullscreen({ mode = "maximized", action = "toggle" }))
hl.bind(secondMod .. " + F",   hl.dsp.window.fullscreen({ action = "toggle" }))
hl.bind(mainMod .. " + P",     hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/presentation"))
hl.bind(mainMod .. " + J",     hl.dsp.layout("togglesplit"))
hl.bind(mainMod .. " + Space", hl.dsp.exec_cmd("~/.config/rofi/launchers/type-1/launcher.sh"))
hl.bind(secondMod .. " + Space", hl.dsp.exec_cmd("~/.config/rofi/launchers/type-1/launcher2.sh"))
hl.bind(mainMod .. " + Slash", hl.dsp.exec_cmd("~/.config/rofi/scripts/calculator.sh"))
hl.bind(mainMod .. " + M",     hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/powermenu"))
hl.bind(mainMod .. " + L",     hl.dsp.exec_cmd("systemctl --user start hyprlock.service"))
hl.bind(mainMod .. " + TAB", hl.dsp.exec_cmd("qs ipc -c overview call overview toggle"))

-- Clipboard
hl.bind(mainMod .. " + V", hl.dsp.exec_cmd("~/.config/rofi/scripts/clipboard.sh"))
hl.bind(mainMod .. " + SHIFT + C", hl.dsp.exec_cmd("bash -c 'wl-paste -p --no-newline | wl-copy --sensitive'"))

-- Utilities
hl.bind(mainMod .. " + N",          hl.dsp.exec_cmd("swaync-client -t -sw"))
hl.bind(mainMod .. " + period",     hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/bemoji-rofi"))
hl.bind(secondMod .. " + S",  hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/screenshot"))
hl.bind(secondMod .. " + T",  hl.dsp.exec_cmd("OCR4Linux --lang eng"))
hl.bind(mainMod .. " + W",          hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/writ"))
hl.bind(secondMod .. " + B",          hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/bookmark"))
hl.bind(mainMod .. " + I",          hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/psearch"))
hl.bind(mainMod .. " + S",          hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/search"))
hl.bind(secondMod .. " + R", hl.dsp.exec_cmd("voxtype record toggle"))
hl.bind(secondMod .. " + I", hl.dsp.exec_cmd("~/.config/scripts/toggle-idle.sh"))
hl.bind(secondMod .. " + N", hl.dsp.exec_cmd("~/.config/scripts/toggle-nightlight.sh"))
hl.bind(mainMod .. " + R", hl.dsp.exec_cmd("~/.config/scripts/remind-prompt.sh"))
hl.bind(mainMod .. " + CTRL + R", hl.dsp.exec_cmd("~/.config/scripts/remind-cancel.sh"))
hl.bind(mainMod .. " + U",          hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/tailscale-menu"))

-- Focus
hl.bind(mainMod .. " + left",  hl.dsp.focus({ direction = "left"  }))
hl.bind(mainMod .. " + right", hl.dsp.focus({ direction = "right" }))
hl.bind(mainMod .. " + up",    hl.dsp.focus({ direction = "up"    }))
hl.bind(mainMod .. " + down",  hl.dsp.focus({ direction = "down"  }))

-- Workspaces
for i = 1, 10 do
	local key = i % 10
    hl.bind(mainMod .. " + " .. key,         hl.dsp.focus({ workspace = i }))
    hl.bind(mainMod .. " + SHIFT + " .. key, hl.dsp.window.move({ workspace = i }))
end

-- Scratchpad: the first special workspace shown in the Super+Tab overview.
hl.bind(mainMod .. " + CTRL + S", hl.dsp.workspace.toggle_special("1"))
hl.bind(secondMod .. " + TAB", hl.dsp.window.move({ workspace = "special:1", follow = false }))

-- Mouse workspace scroll
hl.bind(mainMod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mainMod .. " + mouse_up",   hl.dsp.focus({ workspace = "e-1" }))

-- Move/resize with mouse
hl.bind(mainMod .. " + mouse:272", hl.dsp.window.drag(),   { mouse = true })
hl.bind(mainMod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

---- Function keys ----
-- Volume & brightness
hl.bind("XF86AudioRaiseVolume",  hl.dsp.exec_cmd("wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+"), { locked = true, repeating = true })
hl.bind("XF86AudioLowerVolume",  hl.dsp.exec_cmd("wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-"),      { locked = true, repeating = true })
hl.bind("XF86AudioMute",         hl.dsp.exec_cmd("wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle"),     { locked = true })
hl.bind("XF86AudioMicMute",      hl.dsp.exec_cmd("wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle"),   { locked = true })
hl.bind("XF86MonBrightnessUp",   hl.dsp.exec_cmd("brightnessctl -e4 -n2 set 5%+"),                  { locked = true, repeating = true })
hl.bind("XF86MonBrightnessDown", hl.dsp.exec_cmd("brightnessctl -e4 -n2 set 5%-"),                  { locked = true, repeating = true })

-- Media
hl.bind("XF86AudioNext",  hl.dsp.exec_cmd("playerctl next"),       { locked = true })
hl.bind("XF86AudioPause", hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPlay",  hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPrev",  hl.dsp.exec_cmd("playerctl previous"),   { locked = true })

-- Screenshot
hl.bind("Print",          hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/screenshot full"), { locked = true })

-- Lid: only acts while stay-awake holds the lid inhibitor (see lid.sh); otherwise logind suspends
hl.bind("switch:on:Lid Switch",  hl.dsp.exec_cmd("~/.config/scripts/lid.sh close"), { locked = true })
hl.bind("switch:off:Lid Switch", hl.dsp.exec_cmd("~/.config/scripts/lid.sh open"),  { locked = true })

-- Launcher
hl.bind("XF86Launch1",    hl.dsp.exec_cmd("ghostty --class=btop_float -e btop"), { locked = true })


------------------------------
------- WINDOW RULES ---------
------------------------------

hl.window_rule({
	-- Ignore maximize requests from all apps. You'll probably like this.
	name = "suppress-maximize-events",
	match = { class = ".*" },

	suppress_event = "maximize",
})

hl.window_rule({
	-- Purple border on a maximized window (SUPER+F) that hides other windows on its workspace.
	-- Open-ended ranges like "w[2-]" never match, so the upper bound is needed.
	name  = "maximized-hiding-others",
	match = { fullscreen_state_internal = 1, workspace = "w[2-99]" },

	border_color = "rgb(ff00ff)",
})

-- Rules re-run on fullscreen change and window close, but not on window open.
-- Re-apply maximize on the hidden-behind window so the rule above sees the new count.
hl.on("window.open", function(win)
	local ws = win and win.workspace
	local max = ws and ws.fullscreen_window
	if not max or ws.fullscreen_mode ~= 1 or max.address == win.address then return end
	local target = "address:" .. max.address
	hl.dispatch(hl.dsp.window.fullscreen({ mode = "maximized", action = "unset", window = target }))
	hl.dispatch(hl.dsp.window.fullscreen({ mode = "maximized", action = "set",   window = target }))
end)

-- Starting workspaces. Only applied when the window opens, so it can be moved freely after.
hl.window_rule({ name = "browser-on-1",  match = { initial_class = "^(qutebrowser|org\\.qutebrowser\\.qutebrowser|brave-browser|firefox|chromium)$" }, workspace = "1" })
hl.window_rule({ name = "spotify-on-10", match = { class = "^[Ss]potify$" },                 workspace = "10" }) -- SUPER+0
hl.window_rule({ name = "obsidian-on-3", match = { initial_class = "^md\\.obsidian\\.Obsidian$" }, workspace = "3" })

hl.window_rule({
	-- Brave web apps: tell the app it is fullscreen (hides its top bar) but keep it tiled.
	name  = "brave-webapp-fake-fullscreen",
	match = { class = "^brave-.*-Default$" },
	fullscreen_state = "0 2",
})

hl.window_rule({
    name  = "fix-xwayland-drags",
    match = { class = "^$", title = "^$", xwayland = true, float = true, fullscreen = false, pin = false },
    no_focus = true,
})

hl.window_rule({
    name   = "float-btop",
    match  = { class = "btop_float" },
    float  = true,
    size   = "900 600",
    center = true,
})

hl.window_rule({
    name  = "move-hyprland-run",
    match = { class = "hyprland-run" },
    move  = "20 monitor_h-120",
    float = true,
})

-- hl.window_rule({
--     name   = "float-btop",
--     match  = { class = "btop" },
--     float  = true,
--     size   = "900 600",
--     center = true,
-- })
--
-- hl.window_rule({
--     name   = "writ-float",
--     match  = { class = "writ_float" },
--     float  = true,
--     size   = "700 450",
--     center = true,
-- })
--
-- -- Zoom
-- hl.window_rule({ name = "zoom-menu",             match = { title = "^(menu window)$",                   class = "^(zoom)$" }, stay_focused = true  })
-- hl.window_rule({ name = "zoom-confirm",          match = { title = "^(confirm window)$",                class = "^(zoom)$" }, stay_focused = true  })
-- hl.window_rule({ name = "zoom-annotate-toolbar", match = { title = "^(annotate_toolbar)$",              class = "^(Zoom)$" }, float = true         })
-- hl.window_rule({ name = "zoom-as-toolbar",       match = { title = "^(as_toolbar)$",                    class = "^(Zoom)$" }, float = true         })
-- hl.window_rule({ name = "zoom-main",             match = { title = "^(Zoom Workplace)",                 class = "^(Zoom)$" }, border_size = 0, rounding = 0 })
-- hl.window_rule({ name = "zoom-meeting",          match = { title = "^(Meeting)$",                       class = "^(Zoom)$" }, border_size = 0      })
-- hl.window_rule({ name = "zoom-video-window",     match = { title = "^(zoom_linux_float_video_window)$", class = "^(Zoom)$" }, float = true         })
-- hl.window_rule({ name = "zoom-leave",            match = { title = "^(Leave meeting panel)$",           class = "^(Zoom)$" }, float = true         })
-- hl.window_rule({ name = "zoom-annotation",       match = { title = "^(Annotation - Zoom)$",             class = "^(Zoom)$" }, float = true, no_blur = true })


------------------------------
---- LAYER RULES -------------
------------------------------

-- SwayNC
hl.layer_rule({ match = { namespace = "swaync-control-center"      }, blur = true, ignore_alpha = 0.5 })
hl.layer_rule({ match = { namespace = "swaync-notification-window" }, blur = true, ignore_alpha = 0.5 })

-- Rofi
hl.layer_rule({ match = { namespace = "rofi" }, blur = true, ignore_alpha = 0.5 })

-- Quickshell Overview (namespace switches to "quickshell:overview-blur" when enableBlur=true)
hl.layer_rule({ match = { namespace = "quickshell:overview-blur" }, blur = true, ignore_alpha = 0.2 })

-- HyprMod managed settings
require("hyprland-gui")

-- Added by hyprmoncfg: its generated monitor rules load last, so nothing before this can override the applied layout.
do local path = os.getenv("HOME") .. "/.config/hypr/hyprmoncfg-monitors.lua"; local file = io.open(path, "r"); if file then file:close(); dofile(path) end end
