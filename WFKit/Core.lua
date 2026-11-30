local addonName, ns = ...

ns.commands = {}

function ns.Say(fmt, ...)
  print(("|cff9482c9%s:|r " .. fmt):format(addonName, ...))
end

function ns.Command(name, help, fn)
  ns.commands[name] = { help = help, fn = fn }
end

local queued = {}
local combatFrame = CreateFrame("Frame")
combatFrame:SetScript("OnEvent", function()
  combatFrame:UnregisterEvent("PLAYER_REGEN_ENABLED")
  local run = queued
  queued = {}
  for fn in pairs(run) do
    fn()
  end
end)

function ns.OutOfCombat(fn)
  if InCombatLockdown() then
    queued[fn] = true
    combatFrame:RegisterEvent("PLAYER_REGEN_ENABLED")
  else
    fn()
  end
end

local function usage()
  local names = {}
  for name in pairs(ns.commands) do
    names[#names + 1] = name
  end
  table.sort(names)
  for _, name in ipairs(names) do
    ns.Say("/wf %s  %s", name, ns.commands[name].help)
  end
end

SLASH_WFKIT1 = "/wf"
SlashCmdList.WFKIT = function(msg)
  local cmd, rest = msg:match("^%s*(%S*)%s*(.-)%s*$")
  local entry = ns.commands[cmd]
  if entry then
    entry.fn(rest)
  else
    usage()
  end
end
