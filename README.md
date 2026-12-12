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

## Gear tools

Python 3 scripts with no extra packages that rank items by how much they are worth to a feral druid (cat or bear), a restoration druid or a rogue, and find upgrades for a character. Data goes in data/, which git ignores.

Item data comes from the wow-forever-kb project. Download its database once:

    mkdir -p data
    curl -Lo data/wow_forever.db https://gblaku.github.io/wow-forever-kb/wow_forever.db

The first run also downloads a few game client tables from wago.tools into data/client. They describe random suffixes ("of the Tiger"), so every suffix an item can roll gets its real stats.

- tools/ah.py: fetches one whole auction house from the Umbral Market API, at most once an hour. Default EU PvP Alliance, see --help.
- tools/ep.py: lists items with their value (EP) in attack power or +healing units, filtered by slot, type, level and price. For example tools/ep.py --role cat --slot Head --req 18-33 --level 32 --one-suffix --ah.
- tools/upgrades.py: ranks a character's equipped items by how much the best available item would gain. --armory Name-Surname reads the character from the public Blizzard armory page, otherwise it reads the latest WFKit snapshot.
- tools/site.py: a local web page at http://127.0.0.1:8765/ with the same views, sortable tables and an auction house rescan button.

The armory reader parses the character data embedded in the armory web page. It is not an official API and can break when Blizzard changes the page.

The stat weights use Classic values where Forever is unconfirmed: 14 crit rating, 10 hit rating and 12 dodge rating per percent, 2 AP per strength for cat, 29 agility per percent crit for rogues and 15 mana per intellect. The constants sit at the top of tools/ep.py.

Auction prices are by Umbral Market. Their terms ask for a visible "Data by Umbral Market" link to https://umbralmarket.com/forever wherever prices are shown, item names linked to their Umbral item pages, and that the data is not resold or republished as a price feed. The tools do the first two. Keep that in mind before sharing output.

## License

MIT, see LICENSE.
