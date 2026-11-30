local M = {}

function M.encode(value)
  local out = {}
  local function emit(s)
    out[#out + 1] = s
  end

  local function str(s)
    emit('"' .. s:gsub('[%c"\\]', function(c)
      if c == '"' then return '\\"' end
      if c == "\\" then return "\\\\" end
      if c == "\n" then return "\\n" end
      if c == "\r" then return "\\r" end
      if c == "\t" then return "\\t" end
      return ("\\u%04x"):format(c:byte())
    end) .. '"')
  end

  local function isArray(t)
    local n = 0
    for _ in pairs(t) do
      n = n + 1
    end
    for i = 1, n do
      if t[i] == nil then
        return false
      end
    end
    return true, n
  end

  local function keyOrder(a, b)
    local ta, tb = type(a), type(b)
    if ta ~= tb then
      return ta < tb
    end
    return a < b
  end

  local function encode(v, indent)
    local t = type(v)
    if t == "table" then
      local inner = indent .. "  "
      local array, n = isArray(v)
      if array and n > 0 then
        emit("[\n")
        for i = 1, n do
          emit(inner)
          encode(v[i], inner)
          emit(i < n and ",\n" or "\n")
        end
        emit(indent .. "]")
        return
      end
      local keys = {}
      for k in pairs(v) do
        keys[#keys + 1] = k
      end
      if #keys == 0 then
        emit("{}")
        return
      end
      table.sort(keys, keyOrder)
      emit("{\n")
      for i, k in ipairs(keys) do
        emit(inner)
        str(tostring(k))
        emit(": ")
        encode(v[k], inner)
        emit(i < #keys and ",\n" or "\n")
      end
      emit(indent .. "}")
    elseif t == "string" then
      str(v)
    elseif t == "number" then
      if v ~= v or v == math.huge or v == -math.huge then
        emit("null")
      elseif v == math.floor(v) and math.abs(v) < 2 ^ 53 then
        emit(("%d"):format(v))
      else
        emit(("%.17g"):format(v))
      end
    elseif t == "boolean" then
      emit(tostring(v))
    else
      emit("null")
    end
  end
  encode(value, "")
  emit("\n")
  return table.concat(out)
end

return M
