local here = arg[0]:match("^(.*)/") or "."
local json = dofile(here .. "/json.lua")
local path, global = arg[1], arg[2]
if not path then
  io.stderr:write("usage: svdump.lua <SavedVariables file> [global]\n")
  os.exit(2)
end

local chunk, err = loadfile(path)
if not chunk then
  io.stderr:write(err, "\n")
  os.exit(1)
end
local env = {}
setfenv(chunk, env)
chunk()

local value = env
if global then
  value = env[global]
  if value == nil then
    io.stderr:write("no global ", global, " in ", path, "\n")
    os.exit(1)
  end
end

io.write(json.encode(value))
