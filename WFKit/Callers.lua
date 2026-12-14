local _, ns = ...

local MAX_CALLERS = 5
local MAX_BODY = 255
local ROWS = 20
local ROW_HEIGHT = 16
local COLUMN_WIDTH = 120

local function callers()
  WFKitDB = WFKitDB or {}
  WFKitDB.callers = WFKitDB.callers or {}
  return WFKitDB.callers
end

local function members()
  local out = {}
  local prefix, count = "party", GetNumSubgroupMembers()
  if IsInRaid() then
    prefix, count = "raid", GetNumGroupMembers()
  end
  for i = 1, count do
    local unit = prefix .. i
    if UnitExists(unit) and not UnitIsUnit(unit, "player") then
      local _, class = UnitClass(unit)
      out[#out + 1] = { unit = unit, name = GetUnitName(unit, true), class = class }
    end
  end
  table.sort(out, function(a, b)
    return a.name < b.name
  end)
  return out
end

local function unitFor(name)
  for _, m in ipairs(members()) do
    if m.name == name then
      return m.unit
    end
  end
end

local function clauses(prefix)
  local out = {}
  for _, name in ipairs(callers()) do
    local unit = unitFor(name)
    if unit then
      out[#out + 1] = ("[%s@%starget,harm,nodead] %starget"):format(prefix, unit, unit)
    end
  end
  return out
end

local function fit(prefix, build)
  local list = clauses(prefix)
  while true do
    local body = build(list)
    if #body <= MAX_BODY or #list == 0 then
      return body
    end
    table.remove(list)
  end
end

ns.Retire { "FocusCall" }

ns.Add {
  name = "CallAssist",
  icon = "Ability_Hunter_SniperShot",
  body = function()
    return fit("", function(list)
      local lines = {}
      if #list > 0 then
        lines[#lines + 1] = "/target " .. table.concat(list, "; ")
      end
      lines[#lines + 1] = "/targetenemyplayer [noharm][dead]"
      return table.concat(lines, "\n")
    end)
  end,
}

ns.Add {
  name = "CallFocus",
  icon = "Ability_Hunter_MarkedForDeath",
  body = function()
    return fit("nomod,", function(list)
      local all = { "[nomod,@mouseover,exists,nodead] mouseover" }
      for _, clause in ipairs(list) do
        all[#all + 1] = clause
      end
      all[#all + 1] = "[nomod]"
      return table.concat({
        "/clearfocus [mod:shift]",
        "/target [mod:ctrl] focus",
        "/focus " .. table.concat(all, "; "),
        "/tm [nomod,@focus,exists] !5",
      }, "\n")
    end)
  end,
}

local function colored(name, class)
  local color = class and RAID_CLASS_COLORS and RAID_CLASS_COLORS[class]
  if color and color.colorStr then
    return ("|c%s%s|r"):format(color.colorStr, name)
  end
  return name
end

local function indexOf(list, value)
  for i, v in ipairs(list) do
    if v == value then
      return i
    end
  end
end

local window

local function rowButton(parent)
  local b = CreateFrame("Button", nil, parent)
  b:SetSize(COLUMN_WIDTH, ROW_HEIGHT)
  b:SetHighlightTexture("Interface\\QuestFrame\\UI-QuestTitleHighlight", "ADD")
  local text = b:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
  text:SetPoint("LEFT", 4, 0)
  text:SetJustifyH("LEFT")
  b.text = text
  return b
end

local function refresh()
  if not window or not window:IsShown() then
    return
  end
  local list = callers()
  local group = members()
  local classOf = {}
  for i, button in ipairs(window.group) do
    local m = group[i]
    if m then
      classOf[m.name] = m.class
      local mark = indexOf(list, m.name) and "* " or ""
      button.text:SetText(mark .. colored(m.name, m.class))
      button.name = m.name
      button:Show()
    else
      button:Hide()
    end
  end
  window.empty:SetShown(#group == 0)
  for i, button in ipairs(window.callers) do
    local name = list[i]
    if name then
      local present = classOf[name] ~= nil
      local label = present and colored(name, classOf[name]) or ("|cff808080%s|r"):format(name)
      button.text:SetText(("%d. %s"):format(i, label))
      button.name = name
      button:Show()
    else
      button:Hide()
    end
  end
end

local function toggle(name)
  local list = callers()
  local i = indexOf(list, name)
  if i then
    table.remove(list, i)
  elseif #list < MAX_CALLERS then
    list[#list + 1] = name
  else
    ns.Say("at most %d callers", MAX_CALLERS)
  end
  refresh()
end

local function build()
  local f = CreateFrame("Frame", "WFKitCallersFrame", UIParent, "BasicFrameTemplateWithInset")
  f:SetSize(COLUMN_WIDTH * 3 + 50, ROWS * ROW_HEIGHT + 90)
  f:SetPoint("CENTER")
  f:SetMovable(true)
  f:EnableMouse(true)
  f:RegisterForDrag("LeftButton")
  f:SetScript("OnDragStart", f.StartMoving)
  f:SetScript("OnDragStop", f.StopMovingOrSizing)
  f:SetFrameStrata("DIALOG")
  table.insert(UISpecialFrames, "WFKitCallersFrame")

  local title = f:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
  title:SetPoint("TOP", 0, -5)
  title:SetText("WFKit callers")

  local groupLabel = f:CreateFontString(nil, "OVERLAY", "GameFontNormal")
  groupLabel:SetPoint("TOPLEFT", 14, -32)
  groupLabel:SetText("Group, click to add")

  local callerLabel = f:CreateFontString(nil, "OVERLAY", "GameFontNormal")
  callerLabel:SetPoint("TOPLEFT", 14 + COLUMN_WIDTH * 2 + 16, -32)
  callerLabel:SetText("Callers, in order")

  f.empty = f:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
  f.empty:SetPoint("TOPLEFT", 18, -52)
  f.empty:SetText("not in a group")

  f.group = {}
  for i = 1, ROWS * 2 do
    local b = rowButton(f)
    local column = math.floor((i - 1) / ROWS)
    local row = (i - 1) % ROWS
    b:SetPoint("TOPLEFT", 14 + column * COLUMN_WIDTH, -50 - row * ROW_HEIGHT)
    b:SetScript("OnClick", function(self)
      toggle(self.name)
    end)
    f.group[i] = b
  end

  f.callers = {}
  for i = 1, MAX_CALLERS do
    local b = rowButton(f)
    b:SetPoint("TOPLEFT", 14 + COLUMN_WIDTH * 2 + 16, -50 - (i - 1) * ROW_HEIGHT)
    b:SetScript("OnClick", function(self)
      toggle(self.name)
    end)
    f.callers[i] = b
  end

  local apply = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
  apply:SetSize(100, 22)
  apply:SetPoint("BOTTOMRIGHT", -12, 10)
  apply:SetText("Apply")
  apply:SetScript("OnClick", function()
    ns.SyncMacros(true)
  end)

  local clear = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
  clear:SetSize(100, 22)
  clear:SetPoint("RIGHT", apply, "LEFT", -6, 0)
  clear:SetText("Clear")
  clear:SetScript("OnClick", function()
    wipe(callers())
    refresh()
  end)

  local hint = f:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
  hint:SetPoint("BOTTOMLEFT", 14, 16)
  hint:SetText("Apply updates the CallAssist and CallFocus macros")

  f:Hide()
  f:SetScript("OnShow", refresh)
  f:RegisterEvent("GROUP_ROSTER_UPDATE")
  f:SetScript("OnEvent", refresh)
  return f
end

ns.Command("callers", "pick the players whose targets CallAssist and CallFocus follow", function()
  window = window or build()
  window:SetShown(not window:IsShown())
  refresh()
end)
