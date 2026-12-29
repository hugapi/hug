import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

// Use the installed wheel supplied by the HOPE runner. Keep one Python session
// alive so that a decoding hint leaking into the next submission is observable.
const _session = r'''
import json
import runpy
import sys
from functools import wraps
from pathlib import Path
from hug import _worker
from hug._workspace import Workspace

runtime = runpy.run_path(sys.argv[1])
workspace = Workspace()

def request(op, **fields):
    return workspace.request(dict(op=op, **fields))

original = json.dumps({"name": "Pear", "notes": "orchard " * 100})
result = request("call", module="json", name="loads", args=[original], approval="once")
request("call", module="operator", name="getitem",
        args=[{"$ref": result["result"]["token"]}, "name"], approval="once")
options = request("function_options")["options"]
plan = dict(name="read", parameters={options["inputs"][0]["id"]: "document"},
            revision=options["revision"], projection="text", result="result_2")
path = Path("app.py").resolve()
denied = request("function_preview", **plan)
assert not denied["ok"] and "Require named inputs" in denied["error"]
assert not path.exists()
plan["require_inputs"] = True
preview = request("function_preview", **plan)
assert preview["ok"] and "orchard" not in preview["source"]
saved = request("save_function", filename=path.name, digest=preview["digest"], **plan)
workspace.close()
assert saved["ok"] and path.read_text() == preview["source"]
session = runtime["Session"]()
module = _worker._load(path)
read = module.read
calls = []

@wraps(read)
def counted(document):
    calls.append(document)
    return read(document)

module.read = counted
_worker._async_worker(
    lambda aw: runtime["prepare"](session, module, path, ["read"], aw, None)
)
expected = []
for line in sys.stdin:
    message = json.loads(line)
    if message["action"] == "submit":
        expected.append(message["values"]["document"])
    reply = session.respond(message)
    assert calls == expected
    print(json.dumps(reply), flush=True)
''';

void main() {
  final python = kIsWeb ? null : Platform.environment['HUG_PYTHON'];
  testWidgets(
    'Saved long document recovers on the same form without replay',
    skip: python == null,
    (tester) async {
      final directory = Directory.systemTemp.createTempSync('hug-document-');
      addTearDown(() => directory.deleteSync(recursive: true));
      late Process process;
      late Future<String> errors;
      await tester.runAsync(() async {
        process = await Process.start(python!, [
          '-IB',
          '-c',
          _session,
          File('runtime.py').absolute.path,
        ], workingDirectory: directory.path);
        // Drain stderr outside the fake clock, including during teardown.
        errors = process.stderr.transform(utf8.decoder).join();
      });
      final replies = StreamIterator(
        process.stdout.transform(utf8.decoder).transform(const LineSplitter()),
      );
      addTearDown(() async {
        await process.stdin.close();
        await replies.cancel();
        expect(await process.exitCode, 0, reason: await errors);
      });

      final requests = <Data>[];
      late Completer<Data> pending;
      Future<Data> request(Data message) {
        requests.add(message);
        pending = Completer<Data>();
        return pending.future;
      }

      Future<Data> respond() async {
        final reply = (await tester.runAsync(() async {
          process.stdin.writeln(jsonEncode(requests.last));
          if (!await replies.moveNext()) fail(await errors);
          return jsonDecode(replies.current) as Data;
        }))!;
        pending.complete(reply);
        await tester.pumpAndSettle();
        return reply;
      }

      await tester.pumpWidget(Application(request: request));
      expect(requests.single['action'], 'open');
      final opened = await respond();
      final field = opened['root']['fields'].single;
      expect(field['required'], isTrue);
      expect(field['default'], isNull);
      final input = find.byType(TextField);
      final controller = tester.widget<TextField>(input).controller!;
      expect(controller.text, isEmpty);
      const unknown =
          'Could not confirm the result. Check the outcome before trying again.';
      const blank =
          'This field was blank. If it should contain JSON, enter a complete value.';
      const hint = 'Check that any JSON you supplied is complete and valid.';
      String document(String name) =>
          jsonEncode({'name': name, 'notes': 'orchard ' * 100});
      var count = 1;
      for (final (value, error, result) in [
        ('', unknown, null),
        ('{', '$hint $unknown', null),
        ('{}', unknown, null),
        (document('Pear'), null, 'Pear'),
        (document('Plum'), null, 'Plum'),
      ]) {
        if (value.isNotEmpty) await tester.enterText(input, value);
        await tester.pumpAndSettle();
        expect(requests, hasLength(count));
        await tester.tap(find.widgetWithText(FilledButton, 'Read'));
        await tester.pump();
        count++;
        expect(requests, hasLength(count));
        expect(requests.last, {
          'action': 'submit',
          'id': 'read',
          'values': {'document': value},
        });
        await respond();
        expect(requests, hasLength(count));
        expect(tester.widget<TextField>(input).controller, same(controller));
        expect(controller.text, value);
        expect(find.text(blank), value.isEmpty ? findsOneWidget : findsNothing);
        if (value.isEmpty) {
          expect(tester.widget<TextField>(input).focusNode!.hasFocus, isTrue);
        }
        if (error != null) {
          expect(find.text(error), findsOneWidget);
          if (error == unknown) expect(find.textContaining(hint), findsNothing);
        } else {
          expect(find.textContaining(unknown), findsNothing);
          expect(find.textContaining(hint), findsNothing);
          expect(find.text(result!), findsOneWidget);
        }
      }
      expect(find.text('Pear'), findsNothing);
    },
  );
}
