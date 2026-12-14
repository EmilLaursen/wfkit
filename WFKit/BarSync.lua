local _, ns = ...

local layers = {}

local FORM_BARS = { 0, 72, 84, 96 }

function ns.Bars(map, opts)
  layers[#layers + 1] = { map = map, opts = opts }
end

function ns.AllForms(map)
  local out = {}
  for slot, spec in pairs(map) do
    for _, offset in ipairs(FORM_BARS) do
      out[slot + offset] = spec
    end
  end
  return out
end

local function normalize(spec)
  if not spec then
    return ""
  end
  if type(spec) == "table" then
    for _, kind in ipairs({ "macro", "spell", "item" }) do
      if spec[kind] then
        return kind .. ":" .. tostring(spec[kind])
      end
    end
    return ""
  end
  return spec
end

local function spellName(id)
  if C_Spell and C_Spell.GetSpellName then
    return C_Spell.GetSpellName(id)
  end
  return GetSpellInfo(id)
end

function ns.ActionSpec(slot)
  local kind, id = GetActionInfo(slot)
  if not kind then
    return ""
  end
  if kind == "macro" then
    return "macro:" .. (GetActionText(slot) or tostring(id))
  end
  if kind == "spell" then
    return "spell:" .. (spellName(id) or tostring(id))
  end
  return kind .. ":" .. tostring(id)
end

local function pickup(spec)
  local kind, what = spec:match("^(%a+):(.+)$")
  if kind == "macro" then
    if not GetMacroInfo(what) then
      return false, "no macro " .. what
    end
    PickupMacro(what)
  elseif kind == "spell" then
    if C_Spell and C_Spell.PickupSpell then
      C_Spell.PickupSpell(what)
    else
      PickupSpell(what)
    end
  elseif kind == "item" then
    PickupItem(tonumber(what) or what)
  else
    return false, "cannot place " .. spec
  end
  if not GetCursorInfo() then
    return false, "could not pick up " .. spec
  end
  return true
end

local function place(slot, spec)
  ClearCursor()
  if spec == "" then
    PickupAction(slot)
    ClearCursor()
    return ns.ActionSpec(slot) == ""
  end
  local ok, err = pickup(spec)
  if not ok then
    ClearCursor()
    return false, err
  end
  PlaceAction(slot)
  ClearCursor()
  return ns.ActionSpec(slot) == spec, "slot shows " .. ns.ActionSpec(slot)
end

local function sortedSlots(t)
  local slots = {}
  for k in pairs(t) do
    slots[#slots + 1] = k
  end
  table.sort(slots)
  return slots
end

local function sync(mode)
  local want = ns.Layered(layers, normalize)
  if not next(want) then
    if mode then
      ns.Say("no action bars in the config for this character")
    end
    return
  end
  local base = ns.Base("bars")
  local unmanaged, applied, drift, conflict, failed = {}, {}, {}, {}, {}
  for _, slot in ipairs(sortedSlots(want)) do
    local w, g = want[slot], ns.ActionSpec(slot)
    local verdict = ns.ThreeWay(w, g, base[slot])
    if verdict == "same" then
      base[slot] = w
    elseif verdict == "apply" or mode == "force" then
      local ok, err = place(slot, w)
      if ok then
        base[slot] = w
        applied[#applied + 1] = slot
      else
        failed[#failed + 1] = ("%d (%s)"):format(slot, err or w)
      end
    elseif verdict == "unmanaged" then
      unmanaged[#unmanaged + 1] = slot
    elseif verdict == "drift" then
      drift[#drift + 1] = slot
    else
      conflict[#conflict + 1] = slot
    end
  end
  if mode or #applied > 0 or #failed > 0 then
    ns.Say("action bars: %d placed, %d changed in game, %d conflicts, %d failed", #applied, #drift, #conflict, #failed)
  end
  if #drift > 0 and mode then
    ns.Say("slots changed in game, keep them with tools/binds pull: %s", table.concat(drift, ", "))
  end
  if #unmanaged > 0 then
    ns.Say("slots set in game that WFKit has not managed yet and the config differs: %s. /wf bars force takes the config, tools/binds pull keeps the game",
      table.concat(unmanaged, ", "))
  end
  if #conflict > 0 then
    ns.Say("slot conflicts, the game and the config both changed: %s. /wf bars force applies the config",
      table.concat(conflict, ", "))
  end
  if #failed > 0 then
    ns.Say("could not place: %s", table.concat(failed, ", "))
  end
end

function ns.SyncBars(mode)
  ns.OutOfCombat(function()
    sync(mode)
  end)
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:SetScript("OnEvent", function(_, _, isLogin, isReload)
  if isLogin or isReload then
    C_Timer.After(4, function()
      ns.SyncBars(nil)
    end)
  end
end)

ns.Command("bars", "place action bar contents, /wf bars force overwrites in-game changes", function(arg)
  ns.SyncBars(arg == "force" and "force" or "verbose")
end)
