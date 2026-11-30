local _, ns = ...

ns.cvars = {}

local function text(value)
  if value == true then
    return "1"
  elseif value == false then
    return "0"
  end
  return tostring(value)
end

function ns.CVar(map)
  for name, value in pairs(map) do
    ns.cvars[name] = text(value)
  end
end

local verbose = false

local function apply()
  local changed, unknown = 0, {}
  for name, want in pairs(ns.cvars) do
    local current = C_CVar.GetCVar(name)
    if current == nil then
      unknown[#unknown + 1] = name
    elseif current ~= want then
      C_CVar.SetCVar(name, want)
      changed = changed + 1
    end
  end
  if #unknown > 0 then
    table.sort(unknown)
    ns.Say("unknown CVars: %s", table.concat(unknown, ", "))
  end
  if verbose or changed > 0 then
    ns.Say("%d CVars changed", changed)
  end
  verbose = false
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:SetScript("OnEvent", function(_, _, isLogin, isReload)
  if isLogin or isReload then
    C_Timer.After(2, function()
      ns.OutOfCombat(apply)
    end)
  end
end)

ns.Command("cvars", "apply CVars from the repo now", function()
  verbose = true
  ns.OutOfCombat(apply)
end)
