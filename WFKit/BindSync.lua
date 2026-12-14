local _, ns = ...

local layers = {}
local CHARACTER_SET = 2

function ns.Bind(map, opts)
  layers[#layers + 1] = { map = map, opts = opts }
end

local function normalize(command)
  return command or ""
end

local function game(key)
  return GetBindingAction(key) or ""
end

local function sortedKeys(t)
  local keys = {}
  for k in pairs(t) do
    keys[#keys + 1] = k
  end
  table.sort(keys)
  return keys
end

local function sync(mode)
  local want = ns.Layered(layers, normalize)
  if not next(want) then
    if mode then
      ns.Say("no key bindings in the config for this character")
    end
    return
  end
  local base = ns.Base("binds")
  local unmanaged, applied, drift, conflict = {}, {}, {}, {}
  for _, key in ipairs(sortedKeys(want)) do
    local w, g = want[key], game(key)
    local verdict = ns.ThreeWay(w, g, base[key])
    if verdict == "same" then
      base[key] = w
    elseif verdict == "apply" or mode == "force" then
      if w == "" then
        SetBinding(key)
      else
        SetBinding(key, w)
      end
      base[key] = w
      applied[#applied + 1] = key
    elseif verdict == "unmanaged" then
      unmanaged[#unmanaged + 1] = key
    elseif verdict == "drift" then
      drift[#drift + 1] = key
    else
      conflict[#conflict + 1] = key
    end
  end
  if #applied > 0 or GetCurrentBindingSet() ~= CHARACTER_SET then
    SaveBindings(CHARACTER_SET)
  end
  if mode or #applied > 0 then
    ns.Say("key bindings: %d applied, %d changed in game, %d conflicts", #applied, #drift, #conflict)
  end
  if #drift > 0 and mode then
    ns.Say("changed in game, keep them with tools/binds pull: %s", table.concat(drift, ", "))
  end
  if #unmanaged > 0 then
    ns.Say("keys set in game that WFKit has not managed yet and the config differs: %s. /wf binds force takes the config, tools/binds pull keeps the game",
      table.concat(unmanaged, ", "))
  end
  if #conflict > 0 then
    ns.Say("binding conflicts, the game and the config both changed: %s. /wf binds force applies the config",
      table.concat(conflict, ", "))
  end
end

function ns.SyncBinds(mode)
  ns.OutOfCombat(function()
    sync(mode)
  end)
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:SetScript("OnEvent", function(_, _, isLogin, isReload)
  if isLogin or isReload then
    C_Timer.After(2, function()
      ns.SyncBinds(nil)
    end)
  end
end)

ns.Command("binds", "apply key bindings, /wf binds force overwrites in-game changes", function(arg)
  ns.SyncBinds(arg == "force" and "force" or "verbose")
end)
