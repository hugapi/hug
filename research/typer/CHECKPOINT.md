# CLI parity checkpoint

The source worktree for branch `research/hug3-typer-audit` holds the evolving
research files outside this checkpoint. Find it with `git worktree list`.

- Use its `research/typer/brevity/progress.md` for installed-wheel comparisons
  and `research/typer/goal.md` for the acceptance criteria. Point the scripts
  at a disposable scratch directory and install the wheel under test there.
- See `research/typer/README.md`, `reproduce.sh` and `bench.py` in that worktree
  for the original benchmark setup. Compare fresh wheels under identical
  conditions. The recorded baseline predates these changes.
- For a focused installed smoke test, outside the checkout run
  `python -I -m unittest discover -s "$repo/tests" -p 'test_command*.py'`
  with the wheel environment active and repo set to the source directory.
  Also run test_named_commands.py, test_named_completion.py,
  test_script_commands.py and test_standalone_command.py for CLI dispatch.
