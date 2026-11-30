# WFKit

A World of Warcraft addon for WoW Forever that turns tedious GUI setup into version controlled text.
You write Lua data files, WFKit applies them in game, and it writes snapshots of the game state back out for tools on the host.

## Features

- Macros: create, update and retire macros from definitions. Bodies can be functions, for example to pick the highest healthstone rank you know. Macros re-sync when spells or the group change, and wait for combat to end.
- Key bindings and CVars applied at login.
- Callers window (/wf callers): pick group members in order, and the Assist and FocusCall macros follow their targets, re-targeted automatically when raid positions change.
- Snapshots: character, spellbook, pet, talents, gear, bags, macros, bindings, action bars, quests and group names are saved to WFKitDB.
- Aura inbox: hand ForeverAuras (WeakAuras) aura tables to its import dialog.

## Your own setup

WFKit holds no personal data. Put yours in a second addon that depends on it:

    ## Interface: 16001
    ## Title: WFKitConfig
    ## Dependencies: WFKit

    Macros.lua

with Macros.lua like:

    WFKit.Add {
      name = "Fear",
      perChar = true,
      body = [[
    #showtooltip Fear
    /cast [mod:shift,@mouseover,harm,nodead][mod:shift,@focus,harm,nodead][] Fear
    ]],
    }

    WFKit.Smart { name = "Corruption", spell = "Corruption", perChar = true }
    WFKit.Retire { "OldMacro" }
    WFKit.Bind { ["SHIFT-4"] = false }
    WFKit.CVar { statusText = true, statusTextDisplay = "NUMERIC" }

## Commands

/wf lists them: macros, binds, cvars, callers, snap, auras.

## Tools

The tools run on the host with lua5.1 and need WOW_DIR set to the World of Warcraft folder. WOW_FLAVOR defaults to _forever_.

- tools/install [addon dirs]: symlink WFKit, or the given addon folders, into Interface/AddOns.
- tools/sv [addon] [global]: print an addon's SavedVariables as JSON, for example tools/sv WFKit WFKitDB.
- tools/wadecode.lua file: decode a !WA:2! or !FA:N! import string to JSON with ForeverAuras' own libraries.

SavedVariables reach disk on /reload or logout, and the game overwrites them on exit, so only read them from the host.

## License

MIT, see LICENSE.
