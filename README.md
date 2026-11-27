# Wrestling calendar (WWE + AEW)

A calendar feed that updates itself every day. A GitHub Action reads the official [WWE](https://www.wwe.com/events) and [AEW](https://www.allelitewrestling.com/aew-events) events pages, then rebuilds the `.ics` files in `docs/`.

## Subscribe

| Feed | Link |
|---|---|
| WWE + AEW | `https://raw.githubusercontent.com/Frxsty97/wrestling-calendar/main/docs/wrestling.ics` |
| WWE only | `https://raw.githubusercontent.com/Frxsty97/wrestling-calendar/main/docs/wwe.ics` |
| AEW only | `https://raw.githubusercontent.com/Frxsty97/wrestling-calendar/main/docs/aew.ics` |

- **Google Calendar (web):** Other calendars **+** → *From URL* → paste a link.
- **Proton Calendar:** Settings → Calendars → *Add calendar from URL* → paste a link.

Subscribe with the link. If you import the file instead, it won't update. Google refreshes subscribed calendars on its own schedule, usually every few hours to a day.

If a calendar app refuses the raw link, turn on GitHub Pages (Settings → Pages → *Deploy from a branch* → `main` / `/docs`). Then use `https://frxsty97.github.io/wrestling-calendar/wrestling.ics`.

## What's in it

- **WWE:** RAW, SmackDown and premium live events from wwe.com. wwe.com doesn't list NXT's weekly show, so NXT is added every Tuesday at its usual time.
- **AEW:** Dynamite, Collision and PPVs from allelitewrestling.com.
- **Left out by default:** house shows and live tours, plus ROH and AAA.

Times show in your own time zone. Weekly TV in the US uses its usual broadcast slot (8pm US Eastern = 1am UK). Everything else uses the time the promotion lists, which is often when doors open, so the show may start a little later. Specials on unusual days keep their listed time.

Past events stay for 60 days. If a future event disappears from the official site, it's dropped as cancelled.

## Customising (`config.json`)

- `include_kinds`: add `"house"` for house shows, or `"other_brand"` for ROH and AAA.
- `classify`: which words in an event name count as TV, house show, PPV and so on.
- `tv_slots`: the usual broadcast times for weekly shows.
- `generated_weekly`: shows added on a fixed weekly slot (currently NXT). Delete the entry to drop it.
- `overrides`: set an exact UK start time for one event, for example:
  ```json
  "Royal Rumble": {"start_uk": "2027-02-07 00:00", "hours": 4}
  ```

To update straight away, go to **Actions** → *Update calendar* → **Run workflow**.
