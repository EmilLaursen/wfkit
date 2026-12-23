# WFKit

A World of Warcraft addon for WoW Forever that turns tedious GUI setup into version controlled text.
You write Lua data files, WFKit applies them in game, and it writes snapshots of the game state back out for tools on the host.

## Features

- Macros: create, update and retire macros from definitions. Bodies can be functions, for example to pick the highest healthstone rank you know. Macros re-sync when spells or the group change, and wait for combat to end.
- Key bindings and action bars as code, per character, with three way sync: WFKit applies config changes, keeps changes you make in game and reports them, and never silently overwrites either side. tools/binds.py pulls the game state into a Lua file and compares config, game and what WFKit last applied.
- CVars applied at login.
- Callers window (/wf callers): pick group members in order, and the CallAssist and CallFocus account macros follow their targets, re-targeted automatically when raid positions change.
- Edit protection: WFKit keeps in-game edits to macros it wrote and says so, /wf macros force overwrites them. Macros move between account and character scope when their definition changes scope.
- Modifier swap: WFKit.SwapModifiers(true) swaps mod:shift and mod:ctrl in every macro WFKit writes, for keyboards where Ctrl is the easier modifier.
- Snapshots: character, spellbook, pet, talents, gear, bags, macros, bindings, action bars, quests and group names are saved to WFKitDB.
- Aura inbox: hand ForeverAuras (WeakAuras) aura tables to its import dialog.
- Secret probe (/wf probe): logs when the game hides aura and cooldown data from addons (Forever makes them secret in combat) to WFKitDB.probe.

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
    WFKit.Bind({ Q = "ACTIONBUTTON6" }, { char = "Name" })
    WFKit.Bars({ [1] = "spell:Auto Attack", [4] = "macro:Rejuv", [5] = false }, { char = "Name" })
    WFKit.Bars(WFKit.AllForms { [3] = "macro:Smash" }, { class = "DRUID" })
    WFKit.CVar { statusText = true, statusTextDisplay = "NUMERIC" }

## Commands

/wf lists them: macros, binds, bars, cvars, callers, snap, auras, probe.

## Key bindings and action bars

Bind and Bars take a map and optional scope: none for everyone, { class = "DRUID" } or { char = "Name" }. The most specific scope wins per key or slot. Bars specs are "macro:Name", "spell:Name", "item:id" or false for empty. AllForms copies slots 1 to 12 onto the druid Cat, Prowl and Bear bars (73, 85 and 97 onwards), so a key does the right thing whichever bar the game shows.

WFKit uses the character binding set and remembers per character what it last applied. At login, and with /wf binds or /wf bars:

- config changed, game unchanged: applied.
- game changed, config unchanged: kept, and reported as changed in game.
- both changed, or set in game before WFKit managed it: kept and reported. /wf binds force or /wf bars force applies the config.

Snapshots refresh when bindings or bars change, and reach disk on /reload or logout. On the host:

    tools/binds.py pull Name WFKitConfig/Chars/Name.lua --toc WFKitConfig/WFKitConfig.toc
    tools/binds.py status Name WFKitConfig

pull writes the character's current bindings and bars as a Lua file to review with git diff. status lists every key and slot where config and game differ and what WFKit will do.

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

- tools/itemdb.py: downloads the item database again when the local copy is over 20 hours old. tools/site.py runs it at start.
- tools/ah.py: fetches one whole auction house from the Umbral Market API, at most once an hour, with the daily price history of the house and, once a day, every profession recipe. Default EU PvP Alliance, see --help. ep.py, upgrades.py and the web page can price items by the median daily market value of the last 7 or 30 days (--days).
- tools/craft.py: profit of every recipe of a profession, from auction prices or the vendor price of a reagent. --fish lists fish prices and only the recipes that use fish, for example tools/craft.py --fish --days 7.
- tools/ep.py: lists items with their value (EP) in attack power or +healing units, filtered by slot, type, level and price. For example tools/ep.py --role cat --slot Head --req 18-33 --level 32 --one-suffix --ah.
- tools/upgrades.py: ranks a character's equipped items by how much the best available item would gain. --armory Name-Surname reads the character from the public Blizzard armory page, otherwise it reads the latest WFKit snapshot.
- tools/site.py: a local web page at http://127.0.0.1:8765/ with the same views, sortable tables and an auction house rescan button.

Some items in the item database carry Classic stats as an estimate, because the Forever client still hides them. When such an item shows up in a result or upgrade list, the tools fetch its Forever tooltip from Wowhead once (nether.wowhead.com, about two requests a second, cached for a week in data/wowhead.db) and use those stats instead. Items not checked yet are marked (est) in the terminal and grey with "Classic estimate" on the web page. --no-wowhead turns the lookup off.

The armory reader parses the character data embedded in the armory web page. It is not an official API and can break when Blizzard changes the page.

The stat weights use Classic values where Forever is unconfirmed: 14 crit rating, 10 hit rating and 12 dodge rating per percent, 2 AP per strength for cat, 29 agility per percent crit for rogues and 15 mana per intellect. Forever values: 15 health per stamina, 1 weapon DPS is worth 14 AP but only for auto attacks, Claw and Shred, so cat counts weapon DPS at 70% of that (--weapon-share). Hit counts up to a cap for cat and bear, 8% in PvE and 5% with --pvp, and upgrades.py subtracts the hit already on the other equipped items. --base-hit adds hit from talents. The constants sit at the top of tools/ep.py.

Auction prices are by Umbral Market. Their terms ask for a visible "Data by Umbral Market" link to https://umbralmarket.com/forever wherever prices are shown, item names linked to their Umbral item pages, and that the data is not resold or republished as a price feed. The tools do the first two. Keep that in mind before sharing output.

## License

MIT, see LICENSE.
