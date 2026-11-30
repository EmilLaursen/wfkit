local _, ns = ...

ns.bindings = {}

function ns.Bind(map)
  for key, command in pairs(map) do
    ns.bindings[key] = command
  end
end

local verbose = false

local function apply()
  local changed = 0
  for key, command in pairs(ns.bindings) do
    local want = command or ""
    if (GetBindingAction(key) or "") ~= want then
      if command then
        SetBinding(key, command)
      else
        SetBinding(key)
      end
      changed = changed + 1
    end
  end
  if changed > 0 then
    SaveBindings(GetCurrentBindingSet())
  end
  if verbose or changed > 0 then
    ns.Say("%d key bindings changed", changed)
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

ns.Command("binds", "apply key bindings from the repo now", function()
  verbose = true
  ns.OutOfCombat(apply)
end)
