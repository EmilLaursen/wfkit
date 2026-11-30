local _, ns = ...

ns.auras = {}

function ns.Aura(def)
  table.insert(ns.auras, def)
end

local function label(def)
  return def.d and def.d.id or "?"
end

ns.Command("auras", "list auras from the repo, /wf auras <n> opens the import dialog for one", function(arg)
  local n = tonumber(arg)
  if not n then
    if #ns.auras == 0 then
      ns.Say("no auras defined")
    end
    for i, def in ipairs(ns.auras) do
      ns.Say("%d  %s", i, label(def))
    end
    return
  end
  local def = ns.auras[n]
  if not def then
    ns.Say("no aura %d", n)
    return
  end
  if not (WeakAuras and WeakAuras.Import) then
    ns.Say("ForeverAuras is not loaded")
    return
  end
  local ok, err = WeakAuras.Import({ d = def.d, c = def.c, v = def.v or 2000 })
  if ok == false or (ok == nil and err) then
    ns.Say("import failed: %s", tostring(err))
  end
end)
