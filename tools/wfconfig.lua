local here = arg[0]:match("^(.*)/[^/]*$") or "."
local json = dofile(here .. "/json.lua")

local dir, name, class = arg[1], arg[2], arg[3]
if not (dir and name and class) then
  io.stderr:write("usage: wfconfig.lua <config addon dir> <character name> <CLASS>\n")
  os.exit(2)
end

local toc
for line in io.popen('ls "' .. dir .. '"'):lines() do
  if line:match("%.toc$") then
    toc = dir .. "/" .. line
  end
end
if not toc then
  io.stderr:write("no .toc in " .. dir .. "\n")
  os.exit(1)
end

local binds, bars = {}, {}
local FORM_BARS = { 0, 72, 84, 96 }
local noop = function() end
local api = {
  Bind = function(map, opts) binds[#binds + 1] = { map = map, opts = opts } end,
  Bars = function(map, opts) bars[#bars + 1] = { map = map, opts = opts } end,
  AllForms = function(map)
    local out = {}
    for slot, spec in pairs(map) do
      for _, offset in ipairs(FORM_BARS) do
        out[slot + offset] = spec
      end
    end
    return out
  end,
}
local WFKit = setmetatable(api, { __index = function() return noop end })

local env = setmetatable({ WFKit = WFKit }, { __index = function(_, k)
  local g = _G[k]
  if g ~= nil then
    return g
  end
  return noop
end })

local warnings = {}
local addonTable = {}
for line in io.lines(toc) do
  local file = line:match("^%s*([^#%s][^%s]*%.lua)%s*$")
  if file then
    local chunk, err = loadfile(dir .. "/" .. file:gsub("\\", "/"))
    if chunk then
      setfenv(chunk, env)
      local ok, run = pcall(chunk, "WFKitConfig", addonTable)
      if not ok then
        warnings[#warnings + 1] = file .. ": " .. tostring(run)
      end
    else
      warnings[#warnings + 1] = tostring(err)
    end
  end
end

local function level(opts)
  if not opts then
    return 0
  end
  if opts.char then
    local first = opts.char:match("^([^%-]+)")
    return (opts.char == name or first == name) and 2 or nil
  end
  if opts.class then
    return opts.class == class and 1 or nil
  end
  return 0
end

local function layered(layers, normalize)
  local out, rank = {}, {}
  for _, layer in ipairs(layers) do
    local l = level(layer.opts)
    if l then
      for key, value in pairs(layer.map) do
        if rank[key] == nil or l >= rank[key] then
          out[tostring(key)] = normalize(value)
          rank[key] = l
        end
      end
    end
  end
  return out
end

local function spec(v)
  if not v then
    return ""
  end
  if type(v) == "table" then
    for _, kind in ipairs({ "macro", "spell", "item" }) do
      if v[kind] then
        return kind .. ":" .. tostring(v[kind])
      end
    end
    return ""
  end
  return v
end

io.write(json.encode({
  binds = layered(binds, function(c) return c or "" end),
  bars = layered(bars, spec),
  warnings = warnings,
}))
