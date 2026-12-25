# Browser checks

Use an isolated environment with a Hug 3 wheel installed and its scripts
directory on PATH. The test copies the repository's plain Python shipping
example to a temporary directory and launches the installed CLI on loopback.

```sh
python -m pip install playwright
python -m playwright install chromium
python -m unittest discover -s browser_tests
```

To save full-page screenshots, set `HUG_SCREENSHOTS` to a directory outside
the checkout. The test checks keyboard navigation, successful submission,
validation and recovery with JavaScript disabled at 320 and 960 CSS pixels.
The narrow layout is also checked for overflow under forced colors and
double-size text. This does not substitute for a manual screen reader review.

The second test edits the function, restarts Hug and exercises the new
select control and a default-true checkbox. It checks focus and result
visibility in a 320 × 568 viewport. Successful submissions show the result
above the form, so Tab goes directly to the first field for another quote.
