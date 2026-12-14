local _, ns = ...

local function nonEmpty(s)
  if s ~= nil and s ~= "" then
    return s
  end
end

local function meta()
  local version, build, buildDate, interface = GetBuildInfo()
  return {
    time = time(),
    date = date("%Y-%m-%d %H:%M:%S"),
    version = version,
    build = build,
    buildDate = buildDate,
    interface = interface,
    project = WOW_PROJECT_ID,
    locale = GetLocale(),
  }
end

local function character()
  local _, class = UnitClass("player")
  local _, race = UnitRace("player")
  return {
    name = UnitName("player"),
    realm = GetRealmName(),
    class = class,
    race = race,
    sex = UnitSex("player"),
    level = UnitLevel("player"),
    xp = UnitXP("player"),
    xpMax = UnitXPMax("player"),
    rested = GetXPExhaustion(),
    money = GetMoney(),
    zone = GetZoneText(),
    subzone = nonEmpty(GetSubZoneText()),
    healthMax = UnitHealthMax("player"),
    manaMax = UnitPowerMax("player", 0),
    guid = UnitGUID("player"),
  }
end

local function nameForms(unit)
  local name, realm = UnitName(unit)
  local fullName, fullRealm = UnitFullName(unit)
  return {
    unit = unit,
    name = name,
    realm = realm,
    fullName = fullName,
    fullRealm = fullRealm,
    withRealm = GetUnitName(unit, true),
    guid = UnitGUID(unit),
  }
end

local function names()
  local out = {
    realmName = GetRealmName(),
    normalizedRealm = GetNormalizedRealmName and GetNormalizedRealmName() or nil,
    player = nameForms("player"),
    group = {},
  }
  local prefix, count = "party", GetNumSubgroupMembers()
  if IsInRaid() then
    prefix, count = "raid", GetNumGroupMembers()
  end
  for i = 1, count do
    local unit = prefix .. i
    if UnitExists(unit) then
      local entry = nameForms(unit)
      local target = unit .. "target"
      if UnitExists(target) then
        entry.target = UnitName(target)
      end
      out.group[#out.group + 1] = entry
    end
  end
  return out
end

local function bookItems(bank, first, last, tab, out)
  for i = first, last do
    local item = C_SpellBook.GetSpellBookItemInfo(i, bank)
    if item and item.name then
      out[#out + 1] = {
        tab = tab,
        name = item.name,
        rank = nonEmpty(item.subName),
        id = item.spellID or item.actionID,
        passive = item.isPassive or nil,
        offSpec = item.isOffSpec or nil,
        kind = item.itemType,
      }
    end
  end
end

local function spells()
  local out = {}
  if C_SpellBook and C_SpellBook.GetNumSpellBookSkillLines then
    local bank = Enum.SpellBookSpellBank.Player
    for line = 1, C_SpellBook.GetNumSpellBookSkillLines() do
      local info = C_SpellBook.GetSpellBookSkillLineInfo(line)
      if info then
        bookItems(bank, info.itemIndexOffset + 1, info.itemIndexOffset + info.numSpellBookItems, info.name, out)
      end
    end
  else
    for tab = 1, GetNumSpellTabs() do
      local tabName, _, offset, num = GetSpellTabInfo(tab)
      for i = offset + 1, offset + num do
        local name, rank = GetSpellBookItemName(i, BOOKTYPE_SPELL or "spell")
        local kind, id = GetSpellBookItemInfo(i, BOOKTYPE_SPELL or "spell")
        out[#out + 1] = { tab = tabName, name = name, rank = nonEmpty(rank), id = id, kind = kind }
      end
    end
  end
  return out
end

local function petSpells()
  if not UnitExists("pet") then
    return nil
  end
  local out = {}
  if C_SpellBook and C_SpellBook.HasPetSpells then
    local num = C_SpellBook.HasPetSpells()
    if num and num > 0 then
      bookItems(Enum.SpellBookSpellBank.Pet, 1, num, "Pet", out)
    end
  end
  return {
    name = UnitName("pet"),
    family = UnitCreatureFamily("pet"),
    level = UnitLevel("pet"),
    spells = out,
  }
end

local function specialization()
  local get = C_SpecializationInfo and C_SpecializationInfo.GetSpecialization or GetSpecialization
  local info = C_SpecializationInfo and C_SpecializationInfo.GetSpecializationInfo or GetSpecializationInfo
  local index = get and get()
  if index and info then
    local id, name = info(index)
    return id, name
  end
end

local function talents()
  local t = {}
  t.specID, t.spec = specialization()
  if not (C_ClassTalents and C_ClassTalents.GetActiveConfigID) then
    return t
  end
  local configID = C_ClassTalents.GetActiveConfigID()
  if not configID then
    return t
  end
  t.configID = configID
  if C_Traits.GenerateImportString then
    t.loadout = C_Traits.GenerateImportString(configID)
  end
  local config = C_Traits.GetConfigInfo(configID)
  t.nodes = {}
  for _, treeID in ipairs(config and config.treeIDs or {}) do
    for _, nodeID in ipairs(C_Traits.GetTreeNodes(treeID)) do
      local node = C_Traits.GetNodeInfo(configID, nodeID)
      if node and (node.activeRank or 0) > 0 and node.activeEntry then
        local entry = C_Traits.GetEntryInfo(configID, node.activeEntry.entryID)
        local def = entry and entry.definitionID and C_Traits.GetDefinitionInfo(entry.definitionID)
        local spellID = def and (def.spellID or def.overriddenSpellID)
        t.nodes[#t.nodes + 1] = {
          node = nodeID,
          rank = node.activeRank,
          maxRank = node.maxRanks,
          spellID = spellID,
          name = spellID and C_Spell.GetSpellName(spellID) or nil,
        }
      end
    end
  end
  return t
end

local function gear()
  local out = {}
  for slot = 1, 19 do
    local link = GetInventoryItemLink("player", slot)
    if link then
      out[#out + 1] = { slot = slot, id = GetInventoryItemID("player", slot), link = link }
    end
  end
  return out
end

local function bags()
  local out = {}
  local last = NUM_TOTAL_EQUIPPED_BAG_SLOTS or NUM_BAG_SLOTS or 4
  for bag = 0, last do
    for slot = 1, C_Container.GetContainerNumSlots(bag) do
      local info = C_Container.GetContainerItemInfo(bag, slot)
      if info then
        out[#out + 1] = { bag = bag, slot = slot, id = info.itemID, count = info.stackCount, link = info.hyperlink }
      end
    end
  end
  return out
end

local function macros()
  local out = {}
  local numAccount, numChar = GetNumMacros()
  local function grab(i, scope)
    local name, icon, body = GetMacroInfo(i)
    if name then
      out[#out + 1] = { scope = scope, name = name, icon = icon, body = body }
    end
  end
  for i = 1, numAccount do
    grab(i, "account")
  end
  local base = MAX_ACCOUNT_MACROS or 120
  for i = base + 1, base + numChar do
    grab(i, "character")
  end
  return out
end

local function bindings()
  local out = { set = GetCurrentBindingSet and GetCurrentBindingSet() or nil, keys = {} }
  for i = 1, GetNumBindings() do
    local command, category, key1, key2 = GetBinding(i)
    if key1 or key2 then
      out.keys[#out.keys + 1] = { command = command, category = category, key1 = key1, key2 = key2 }
    end
  end
  return out
end

local function actionBars()
  local out = {}
  for slot = 1, 180 do
    local kind, id, sub = GetActionInfo(slot)
    if kind then
      out[#out + 1] = { slot = slot, kind = kind, id = id, sub = nonEmpty(sub), text = nonEmpty(GetActionText(slot)),
        spec = ns.ActionSpec and ns.ActionSpec(slot) or nil }
    end
  end
  return out
end

local function quests()
  local out = {}
  if C_QuestLog and C_QuestLog.GetNumQuestLogEntries then
    for i = 1, C_QuestLog.GetNumQuestLogEntries() do
      local q = C_QuestLog.GetInfo(i)
      if q and not q.isHeader then
        out[#out + 1] = {
          id = q.questID,
          title = q.title,
          level = q.level,
          complete = C_QuestLog.IsComplete and C_QuestLog.IsComplete(q.questID) or nil,
        }
      end
    end
  else
    for i = 1, GetNumQuestLogEntries() do
      local title, level, _, isHeader, _, isComplete, _, questID = GetQuestLogTitle(i)
      if title and not isHeader then
        out[#out + 1] = { id = questID, title = title, level = level, complete = isComplete == 1 or nil }
      end
    end
  end
  return out
end

local SECTIONS = {
  { "meta", meta },
  { "character", character },
  { "names", names },
  { "spells", spells },
  { "pet", petSpells },
  { "talents", talents },
  { "gear", gear },
  { "bags", bags },
  { "macros", macros },
  { "bindings", bindings },
  { "actionBars", actionBars },
  { "quests", quests },
}

local function take()
  local snap, errors = {}, {}
  for _, section in ipairs(SECTIONS) do
    local key, fn = section[1], section[2]
    local ok, result = pcall(fn)
    if ok then
      snap[key] = result
    else
      errors[key] = tostring(result)
    end
  end
  if next(errors) then
    snap.errors = errors
  end
  WFKitDB = WFKitDB or {}
  WFKitDB.snapshots = WFKitDB.snapshots or {}
  for key in pairs(WFKitDB.snapshots) do
    if not key:match("^Player%-") then
      WFKitDB.snapshots[key] = nil
    end
  end
  WFKitDB.snapshots[UnitGUID("player") or UnitName("player")] = snap
  return snap, errors
end

local MIN_INTERVAL = 60
local lastTaken = 0
local scheduled = false

local function takeSoon(delay, force)
  if scheduled then
    return
  end
  if not force and GetTime() - lastTaken < MIN_INTERVAL then
    return
  end
  scheduled = true
  C_Timer.After(delay, function()
    scheduled = false
    lastTaken = GetTime()
    take()
  end)
end

local frame = CreateFrame("Frame")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:RegisterEvent("PLAYER_REGEN_ENABLED")
frame:RegisterEvent("PLAYER_LEVEL_UP")
frame:RegisterEvent("SPELLS_CHANGED")
frame:RegisterEvent("GROUP_ROSTER_UPDATE")
frame:RegisterEvent("UPDATE_BINDINGS")
frame:RegisterEvent("ACTIONBAR_SLOT_CHANGED")
frame:SetScript("OnEvent", function(_, event, isLogin, isReload)
  if event == "PLAYER_ENTERING_WORLD" then
    if isLogin or isReload then
      takeSoon(5, true)
    end
  elseif event == "PLAYER_LEVEL_UP" then
    takeSoon(2, true)
  elseif event == "UPDATE_BINDINGS" or event == "ACTIONBAR_SLOT_CHANGED" then
    takeSoon(5, true)
  else
    takeSoon(3, false)
  end
end)

ns.Command("snap", "take a snapshot now, it reaches disk on /reload or logout", function()
  lastTaken = GetTime()
  local _, errors = take()
  local failed = {}
  for key in pairs(errors) do
    failed[#failed + 1] = key
  end
  table.sort(failed)
  if #failed > 0 then
    ns.Say("snapshot taken, failed sections: %s", table.concat(failed, ", "))
  else
    ns.Say("snapshot taken")
  end
end)
