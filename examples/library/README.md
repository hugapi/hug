# Edit two books with one form

Run [books.py](books.py) from this directory with an installed Hug 3
development wheel. The catalog lives in memory. Anyone can select either
fictional account, so keep this on loopback and use sample data only.

## Try the desktop app

With the native extra installed, run

```sh
hug ui --native --sign-in books.py
```

Enter `Demo Ada` in the masked prompt. Choose **Book 8**, enter
`Greenhouses` and press **Save title**. The table shows Greenhouses above
Modern Gardens and names Ada as the editor. Follow **Library** and open
**Book 7**. Its title is still Local History.

Close the window and run the command again with `Demo Lin`. Lin can see
and rename only Book 7. Each new process starts with the original catalog.

## Try the same pages over HTTP

Run `hug ui --web --no-open books.py`. Set `BASE` in a second terminal to the printed
loopback URL without its trailing slash. Then compare the two accounts.

```sh
curl -i -H 'Authorization: Demo Ada' "$BASE/"
curl -i -H 'Authorization: Demo Ada' "$BASE/books/8"
curl -i -H 'Authorization: Demo Lin' "$BASE/books/8"
```

Ada receives a page with the title history and a form. Lin receives 403.
An ordinary browser tab also receives 403 without the demo header.
The masked sign-in prompt belongs to the desktop app. Stop the web
server with Ctrl+C.

## Follow a change

1. The root page uses `hug.link` with the page function and a book ID.
   Removing a link alone would still leave the URL reachable. The book
   page checks permission before building any controls.
2. Both `partial` calls bind the same book ID on the server. The only
   public field is `title`. Hug supplies the account separately.
3. The writer checks permission again under the lock, rejects a blank
   title and keeps the three most recent entries. The reader checks
   permission independently. Its table refreshes after a successful save.

A form for Book 7 cannot be reused to rename Book 8, even by Ada. Two
valid edits to the **same** book are ordered by the lock. The last save
wins. This example has no revision conflict check or persistent storage.

From the repository root, run the [installed tests](../../tests/test_library.py)
to submit real forms with their cookies and check the resulting rows.

```sh
python -IB -m unittest discover -s tests -p test_library.py -v
```
