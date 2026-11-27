# Wrestling calendar (WWE + AEW)

A calendar feed that updates itself every day. A GitHub Action reads the upcoming WWE and AEW events from [Cagematch](https://www.cagematch.net), then rebuilds the `.ics` files in `docs/`.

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

- Weekly TV: RAW, SmackDown, NXT, Dynamite and Collision
- Premium live events, PPVs, specials and streaming shows
- No house shows

Shows in the USA or Canada use their usual slot (8pm US Eastern, shown in UK time). Everything else is an all-day event until you set a time. Past events stay for 60 days. If a future event disappears from Cagematch, it's dropped as cancelled.

## Customising (`config.json`)

- `include_types`: Cagematch event types to keep. Add `"House Show"` if you want them.
- `default_times.rules`: usual start times and lengths for weekly shows.
- `overrides`: set an exact UK start time for one event, for example:
  ```json
  "WWE Royal Rumble 2027": {"start_uk": "2027-02-07 00:00", "hours": 4}
  ```
- `promotions`: add another promotion by its Cagematch number (for example ROH is `122`).

To update straight away, go to **Actions** → *Update calendar* → **Run workflow**.
