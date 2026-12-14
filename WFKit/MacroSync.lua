local _, ns = ...

ns.macros = {}
ns.retired = {}

function ns.Retire(names)
  for _, name in ipairs(names) do
    table.insert(ns.retired, name)
  end
end

local DEFAULT_ICON = "INV_Misc_QuestionMark"
local MAX_BODY = 255

local function limits()
  return MAX_ACCOUNT_MACROS or 120, MAX_CHARACTER_MACROS or 18
end

function ns.Add(def)
  table.insert(ns.macros, def)
end

function ns.Known(spellID)
  return IsPlayerSpell(spellID)
end

function ns.KnowsName(spell)
  if C_Spell and C_Spell.GetSpellInfo then
    return C_Spell.GetSpellInfo(spell) ~= nil
  end
  return GetSpellInfo(spell) ~= nil
end

local SMART = [[
#showtooltip %s
/cast [mod:shift,@mouseover,harm,nodead][mod:shift,@focus,harm,nodead][] %s
]]

function ns.Smart(def)
  local spell = def.spell
  def.spell = nil
  def.body = function()
    if not ns.KnowsName(spell) then
      return nil
    end
    return SMART:format(spell, spell)
  end
  ns.Add(def)
end

function ns.FormIndex(spell)
  if not GetNumShapeshiftForms then
    return nil
  end
  for i = 1, GetNumShapeshiftForms() do
    local _, _, _, spellID = GetShapeshiftFormInfo(i)
    local name = spellID and (C_Spell and C_Spell.GetSpellName and C_Spell.GetSpellName(spellID) or GetSpellInfo(spellID))
    if name == spell then
      return i
    end
  end
end

function ns.Highest(ranks)
  for i = #ranks, 1, -1 do
    if ns.Known(ranks[i][1]) then
      return ranks[i]
    end
  end
end

local say = ns.Say

local function normalize(body)
  return (body:gsub("\r", ""):gsub("%s+$", ""))
end

local function wanted(def, class)
  if def.class and def.class ~= class then
    return nil
  end
  local body = def.body
  if type(body) == "function" then
    body = body()
  end
  if not body then
    return nil
  end
  return normalize(ns.ModSwap(body))
end

local pending = false
local frame = CreateFrame("Frame")

local function writtenFor(def)
  WFKitDB = WFKitDB or {}
  WFKitDB.written = WFKitDB.written or {}
  local key = def.perChar and (UnitGUID("player") or "character") or "account"
  WFKitDB.written[key] = WFKitDB.written[key] or {}
  return WFKitDB.written[key]
end

local lastKept = ""

local function wrongScope(def)
  local numAccount, numChar = GetNumMacros()
  local maxAccount = limits()
  if def.perChar then
    return 1, numAccount
  end
  return maxAccount + 1, maxAccount + numChar
end

local ACTION_SLOTS = 180

local function slotsHolding(name)
  local slots = {}
  for slot = 1, ACTION_SLOTS do
    local kind = GetActionInfo(slot)
    if kind == "macro" and GetActionText(slot) == name then
      slots[#slots + 1] = slot
    end
  end
  return slots
end

local function placeAgain(name, slots)
  for _, slot in ipairs(slots) do
    ClearCursor()
    PickupMacro(name)
    PlaceAction(slot)
    ClearCursor()
  end
end

local function moveOut(def, body, force)
  local old = writtenFor({ perChar = not def.perChar })
  local first, last = wrongScope(def)
  local moved, slots = 0, nil
  for index = last, first, -1 do
    local name, _, current = GetMacroInfo(index)
    if name == def.name then
      local now = normalize(current or "")
      if force or now == body or old[def.name] == now then
        slots = slots or slotsHolding(def.name)
        DeleteMacro(index)
        moved = moved + 1
      end
    end
  end
  if moved > 0 then
    old[def.name] = nil
  end
  return moved, slots
end

local function adopted(def)
  WFKitDB.adopted = WFKitDB.adopted or {}
  local key = def.perChar and (UnitGUID("player") or "character") or "account"
  return WFKitDB.adopted[key], key
end

local function sync(verbose, force)
  if InCombatLockdown() then
    pending = true
    frame:RegisterEvent("PLAYER_REGEN_ENABLED")
    return
  end
  pending = false

  local _, class = UnitClass("player")
  local created, updated, skipped, removed, moved = 0, 0, 0, 0, 0
  local kept = {}
  local adoptKeys = {}

  for _, name in ipairs(ns.retired) do
    if GetMacroInfo(name) then
      DeleteMacro(name)
      removed = removed + 1
    end
  end

  for _, def in ipairs(ns.macros) do
    local body = wanted(def, class)
    if body and #body > MAX_BODY then
      say("%s is %d characters, the limit is %d, skipped", def.name, #body, MAX_BODY)
      skipped = skipped + 1
    elseif body then
      local movedHere, movedSlots = moveOut(def, body, force)
      moved = moved + movedHere
      local store = writtenFor(def)
      local isAdopted, adoptKey = adopted(def)
      adoptKeys[adoptKey] = true
      local name, _, current = GetMacroInfo(def.name)
      if not name then
        local numAccount, numChar = GetNumMacros()
        local maxAccount, maxChar = limits()
        local full = def.perChar and numChar >= maxChar
          or not def.perChar and numAccount >= maxAccount
        if full then
          say("no free %s macro slot for %s", def.perChar and "character" or "account", def.name)
          skipped = skipped + 1
        else
          CreateMacro(def.name, def.icon or DEFAULT_ICON, body, def.perChar and true or nil)
          store[def.name] = body
          created = created + 1
          if movedSlots then
            placeAgain(def.name, movedSlots)
          end
        end
      else
        local now = normalize(current or "")
        if now == body then
          store[def.name] = body
        elseif force or store[def.name] == now or (not isAdopted and store[def.name] == nil) then
          EditMacro(def.name, def.name, nil, body)
          store[def.name] = body
          updated = updated + 1
        else
          kept[#kept + 1] = def.name
        end
      end
    end
  end

  for key in pairs(adoptKeys) do
    WFKitDB.adopted[key] = true
  end

  if verbose or created + updated + skipped + removed + moved > 0 then
    say("%d created, %d updated, %d moved, %d removed, %d skipped", created, updated, moved, removed, skipped)
  end
  local keptText = table.concat(kept, ", ")
  if #kept > 0 and (verbose or keptText ~= lastKept) then
    say("kept your in-game edits to %s, /wf macros force overwrites them", keptText)
  end
  lastKept = keptText
end

local debounce
local function schedule(delay)
  if debounce then
    debounce:Cancel()
  end
  debounce = C_Timer.NewTimer(delay, function()
    debounce = nil
    sync(false)
  end)
end

function ns.SyncMacros(verbose)
  sync(verbose)
end

frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:RegisterEvent("SPELLS_CHANGED")
frame:RegisterEvent("GROUP_ROSTER_UPDATE")
frame:RegisterEvent("UPDATE_SHAPESHIFT_FORMS")
frame:SetScript("OnEvent", function(_, event, isLogin, isReload)
  if event == "PLAYER_ENTERING_WORLD" then
    if isLogin or isReload then
      schedule(2)
    end
  elseif event == "SPELLS_CHANGED" or event == "GROUP_ROSTER_UPDATE" or event == "UPDATE_SHAPESHIFT_FORMS" then
    schedule(1)
  elseif event == "PLAYER_REGEN_ENABLED" then
    frame:UnregisterEvent("PLAYER_REGEN_ENABLED")
    if pending then
      sync(false)
    end
  end
end)

ns.Command("macros", "sync macros now, /wf macros force also overwrites in-game edits", function(arg)
  sync(true, arg == "force")
end)
