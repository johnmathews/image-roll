The parts of a panel, one at a time.

## Use

- For two to five parts of one thing, when a panel has no room for all of them: Sliders and Curve on the DefineScreen (mockup `261225-tone-curve`, option 1B). On a phone "Clipping" is a third. The EditView has "Preset", "Light" and "Curve", and "Clipping" and "Crop" too on a phone (mockup `261226-edit-raw-and-presets`). Each part has a name of one word.
- **The tabs** are one row of buttons of one width, `space-1` apart, at the top of the panel. Each is 28px tall with `radius-sm` corners, a 1px `control-border` and its name in `label`.
- **The chosen one** has a `tile` fill and an `ink` border. It is no main action, so it never takes `accent`.
- What all parts share, such as "Save changes", stands under them and stays when the part changes. When a part is too tall for the window, it scrolls between the tabs and that foot, which both stay.
- **Under 640px** a tab is 36px tall and takes a press over 44px of height. Five tabs share the row by the length of their names, so "Clipping" is wider than "Light" and none is cut at 375px.

## What a hidden part must say

A part that is out of sight still counts. When it changes what the shown part means, the shown part says so in words. The Curve tab does: "The line leaves out the sliders: Shadows +20, Highlights −15."

## States

- **Hover:** a `tile` fill. **Focus:** a solid 2px `focus` ring at a 2px offset.
- The choice stays while the reader goes to another photo or preset, and it is the first part again after a new login.

## By keyboard and by ear

Tab reaches the chosen tab, and Tab again goes into its part. A part whose controls are all off takes the focus itself, so the arrows can scroll it. The left and right arrows go to the next tab and show its part at once. In the EditView P goes to "Preset" and T to the next one, from anywhere in the view, and a click or a tap on a tab gives the focus back to the view (EditView, Where the keys go). A screen reader hears a list of tabs with a name, "Look" or "Edits", and which one is chosen.

## Never

A tab for another screen: that is a row in the AppShell. A tab with a count or an icon. A tab that is off.

## You provide

The name of the set, and each part's name and content.

## In the app

`PanelTabs.vue`, on Reka UI's `TabsRoot`, `TabsList`, `TabsTrigger` and `TabsContent`.
