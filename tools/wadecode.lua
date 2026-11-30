local here = arg[0]:match("^(.*)/") or "."
local json = dofile(here .. "/json.lua")
local path = arg[1]
local wowDir = os.getenv("WOW_DIR")
local libs = arg[2] or (wowDir and wowDir .. "/" .. (os.getenv("WOW_FLAVOR") or "_forever_") .. "/Interface/AddOns/ForeverAuras/Libs")
if not path or not libs then
  io.stderr:write("usage: wadecode.lua <file with import string> [libs dir], or set WOW_DIR\n")
  os.exit(2)
end

local function fail(msg)
  io.stderr:write(msg, "\n")
  os.exit(1)
end

strmatch, strbyte, strchar, strsub, strlen, strfind, strformat = string.match, string.byte, string.char, string.sub, string.len, string.find, string.format
gsub, format, tinsert, tremove, wipe = string.gsub, string.format, table.insert, table.remove, function(t) for k in pairs(t) do t[k] = nil end return t end
dofile(libs .. "/LibStub/LibStub.lua")
dofile(libs .. "/LibDeflate/LibDeflate.lua")
dofile(libs .. "/LibSerialize/LibSerialize.lua")
local LibDeflate = LibStub("LibDeflate")
local LibSerialize = LibStub("LibSerialize")

local f = assert(io.open(path, "rb"))
local text = f:read("*a"):gsub("%s", "")
f:close()

local version, payload = text:match("^!%u%u:(%d+)!(.+)$")
if not version then
  fail("not a !WA:N! or !FA:N! string")
end
if tonumber(version) < 2 then
  fail("encoding version " .. version .. " uses LibCompress and AceSerializer, not supported")
end

local compressed = LibDeflate:DecodeForPrint(payload)
if not compressed then
  fail("printable decoding failed")
end
local serialized = LibDeflate:DecompressDeflate(compressed)
if not serialized then
  fail("decompression failed")
end
local ok, data = LibSerialize:Deserialize(serialized)
if not ok then
  fail("deserialize failed: " .. tostring(data))
end
io.write(json.encode(data))
