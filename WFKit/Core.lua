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

ns.swapModifiers = false

function ns.SwapModifiers(on)
  ns.swapModifiers = on and true or false
end

local SWAP = { shift = "ctrl", ctrl = "shift", lshift = "lctrl", rshift = "rctrl", lctrl = "lshift", rctrl = "rshift" }

local function swapKeys(keys)
  return (keys:gsub("%a+", function(key)
    return SWAP[key:lower()] or key
  end))
end

function ns.ModSwap(body)
  if not ns.swapModifiers or type(body) ~= "string" then
    return body
  end
  return (body:gsub("([Mm][Oo][Dd]%a*:)([%a/]+)", function(prefix, keys)
    return prefix .. swapKeys(keys)
  end))
end

function ns.Specificity(opts)
  if not opts then
    return 0
  end
  if opts.char then
    local name = UnitName("player")
    if opts.char ~= name and opts.char:match("^([^%-]+)") ~= name then
      return nil
    end
    return 2
  end
  if opts.class then
    local _, class = UnitClass("player")
    if opts.class ~= class then
      return nil
    end
    return 1
  end
  return 0
end

function ns.Layered(layers, normalize)
  local out, rank = {}, {}
  for _, layer in ipairs(layers) do
    local level = ns.Specificity(layer.opts)
    if level then
      for key, value in pairs(layer.map) do
        if rank[key] == nil or level >= rank[key] then
          out[key] = normalize(value)
          rank[key] = level
        end
      end
    end
  end
  return out
end

function ns.Base(kind)
  WFKitDB = WFKitDB or {}
  WFKitDB.base = WFKitDB.base or {}
  local guid = UnitGUID("player") or "unknown"
  WFKitDB.base[guid] = WFKitDB.base[guid] or {}
  WFKitDB.base[guid][kind] = WFKitDB.base[guid][kind] or {}
  return WFKitDB.base[guid][kind]
end

function ns.ThreeWay(want, game, base)
  if want == game then
    return "same"
  end
  if base == nil then
    return game == "" and "apply" or "unmanaged"
  end
  if game == base then
    return "apply"
  end
  if want == base then
    return "drift"
  end
  if game == "" then
    return "apply"
  end
  return "conflict"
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
