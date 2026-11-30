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
  return normalize(body)
end

local pending = false
local frame = CreateFrame("Frame")

local function sync(verbose)
  if InCombatLockdown() then
    pending = true
    frame:RegisterEvent("PLAYER_REGEN_ENABLED")
    return
  end
  pending = false

  local _, class = UnitClass("player")
  local created, updated, skipped, removed = 0, 0, 0, 0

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
          created = created + 1
        end
      elseif normalize(current or "") ~= body then
        EditMacro(def.name, def.name, nil, body)
        updated = updated + 1
      end
    end
  end

  if verbose or created + updated + skipped + removed > 0 then
    say("%d created, %d updated, %d removed, %d skipped", created, updated, removed, skipped)
  end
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
frame:SetScript("OnEvent", function(_, event, isLogin, isReload)
  if event == "PLAYER_ENTERING_WORLD" then
    if isLogin or isReload then
      schedule(2)
    end
  elseif event == "SPELLS_CHANGED" or event == "GROUP_ROSTER_UPDATE" then
    schedule(1)
  elseif event == "PLAYER_REGEN_ENABLED" then
    frame:UnregisterEvent("PLAYER_REGEN_ENABLED")
    if pending then
      sync(false)
    end
  end
end)

ns.Command("macros", "create, update and retire macros now", function()
  sync(true)
end)
