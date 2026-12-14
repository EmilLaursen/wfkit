local _, ns = ...

local MAX_ENTRIES = 500

local function isSecret(value)
  return type(issecretvalue) == "function" and issecretvalue(value) or false
end

local function ask(fn)
  if type(fn) ~= "function" then
    return "missing"
  end
  local ok, value = pcall(fn)
  if not ok then
    return "error"
  end
  if isSecret(value) then
    return "secret"
  end
  return value
end

local function plain(value)
  if value == nil or isSecret(value) then
    return isSecret(value) and "secret" or nil
  end
  local t = type(value)
  if t == "number" or t == "string" or t == "boolean" then
    return value
  end
  return tostring(value)
end

local function debuffState(unit)
  if not (C_UnitAuras and C_UnitAuras.GetAuraDataByIndex) or not UnitExists(unit) then
    return nil
  end
  local ok, aura = pcall(C_UnitAuras.GetAuraDataByIndex, unit, 1, "HARMFUL")
  if not ok then
    return { error = tostring(aura) }
  end
  if aura == nil then
    return { none = true }
  end
  if isSecret(aura) then
    return { secretTable = true }
  end
  return {
    spellIdSecret = isSecret(aura.spellId),
    nameSecret = isSecret(aura.name),
    expirationSecret = isSecret(aura.expirationTime),
    stacksSecret = isSecret(aura.applications),
    spellId = not isSecret(aura.spellId) and aura.spellId or nil,
    name = not isSecret(aura.name) and aura.name or nil,
  }
end

local function state()
  local inInstance, instanceType = IsInInstance()
  local secrets = C_Secrets or {}
  return {
    aurasSecret = ask(secrets.ShouldAurasBeSecret),
    cooldownsSecret = ask(secrets.ShouldCooldownsBeSecret),
    inCombat = InCombatLockdown() and true or false,
    zone = GetZoneText(),
    instance = inInstance and instanceType or "none",
    mapID = C_Map and C_Map.GetBestMapForUnit and C_Map.GetBestMapForUnit("player") or nil,
    battleground = C_PvP and C_PvP.IsBattleground and C_PvP.IsBattleground() or nil,
  }
end

local function log()
  WFKitDB = WFKitDB or {}
  WFKitDB.probe = WFKitDB.probe or {}
  return WFKitDB.probe
end

local function record(event, extra)
  local entry = state()
  entry.time = time()
  entry.date = date("%Y-%m-%d %H:%M:%S")
  entry.event = event
  if extra then
    for k, v in pairs(extra) do
      entry[k] = v
    end
  end
  local entries = log()
  entries[#entries + 1] = entry
  while #entries > MAX_ENTRIES do
    table.remove(entries, 1)
  end
  return entry
end

local sampledPlayer, sampledTarget = false, false

local EVENTS = {
  "PLAYER_ENTERING_WORLD",
  "ADDON_RESTRICTION_STATE_CHANGED",
  "PLAYER_REGEN_DISABLED",
  "PLAYER_REGEN_ENABLED",
  "ZONE_CHANGED_NEW_AREA",
  "PVP_MATCH_ACTIVE",
  "PVP_MATCH_COMPLETE",
  "PVP_MATCH_INACTIVE",
  "ENCOUNTER_START",
  "ENCOUNTER_END",
  "CHALLENGE_MODE_START",
}

local frame = CreateFrame("Frame")
for _, event in ipairs(EVENTS) do
  pcall(frame.RegisterEvent, frame, event)
end
pcall(frame.RegisterUnitEvent, frame, "UNIT_AURA", "player", "target")

frame:SetScript("OnEvent", function(_, event, a, b)
  local ok, err = pcall(function()
    if event == "UNIT_AURA" then
      if not InCombatLockdown() then
        return
      end
      if a == "player" and not sampledPlayer then
        local d = debuffState("player")
        if d and not d.none then
          sampledPlayer = true
          record("debuff on player", { debuff = d })
        end
      elseif a == "target" and not sampledTarget then
        local d = debuffState("target")
        if d and not d.none then
          sampledTarget = true
          record("debuff on target", { debuff = d })
        end
      end
      return
    end
    if event == "PLAYER_REGEN_DISABLED" or event == "PLAYER_REGEN_ENABLED" then
      sampledPlayer, sampledTarget = false, false
    end
    local extra
    if event == "ADDON_RESTRICTION_STATE_CHANGED" then
      extra = { restrictionType = plain(a), restrictionState = plain(b) }
    end
    record(event, extra)
  end)
  if not ok then
    record("probe error", { error = tostring(err) })
  end
end)

ns.Command("probe", "show whether auras and cooldowns are secret right now", function()
  local s = record("manual", {
    playerDebuff = debuffState("player"),
    targetDebuff = debuffState("target"),
  })
  ns.Say("auras secret: %s, cooldowns secret: %s, in combat: %s, %s (%s), %d log entries",
    tostring(s.aurasSecret), tostring(s.cooldownsSecret), tostring(s.inCombat),
    s.zone or "?", s.instance, #log())
end)
