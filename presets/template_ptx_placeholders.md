# MixPrep Template PTX Placeholders

The actual Pro Tools template files are intentionally not checked in here.
Place or package the required `.ptx` files in the configured `templates/`
directory before running a mutating import workflow.

Default required files:

- `templates/流行立体声混音模板.ptx`
- `templates/古典立体声混音模板.ptx`
- `templates/杜比全景声混音模板.ptx`

The filenames and template registration names are configurable in
`presets/session_templates.yaml`.

Normal workflow:

1. Use `CId_CreateSession` with `create_from_template=True` so user imports
   happen in a new session derived from the selected template.
2. Use `CId_OpenSession` with the template path only for inspection, validation,
   or explicit template maintenance.
3. Do not rely on `CId_CreateSignalPath` to create missing Bus paths. Required
   buses must already exist in the `.ptx`.
