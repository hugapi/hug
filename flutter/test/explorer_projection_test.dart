import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

Future<void> _tap(WidgetTester tester, String label) async {
  final target = find.text(label).last;
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

Future<List<Data>> _open(
  WidgetTester tester,
  String module,
  Data form,
  Data Function(Data) respond, {
  bool external = false,
}) async {
  final requests = <Data>[];
  await tester.pumpWidget(
    Application(
      request: (message) async {
        switch (message['action']) {
          case 'open':
            return {
              'explorer': <String, dynamic>{
                'module': module,
                'symbol': form['name'],
                'external': external,
                'workspace': true,
                if (!external)
                  'reviewed': {
                    module: [form['name']],
                  },
                'modules': [
                  {'name': module, 'kind': 'module'},
                ],
              },
            };
          case 'describe':
            return {
              'name': module,
              'symbols': [form],
            };
          default:
            requests.add(message);
            return respond(message);
        }
      },
    ),
  );
  await tester.pumpAndSettle();
  return requests;
}

void main() {
  testWidgets(
    'Projected dictionary keys warn and block result and value reuse',
    (tester) async {
      // Both responses display identical JSON. Only the first lost a key type.
      const guidance =
          'This preview shows dictionary keys as text. '
          'Original key types are lost, so reuse is unavailable.';
      const projected = "{1: 'Amber'}";
      const complete = "{'1': 'Amber'}";
      final requests = await _open(
        tester,
        'ast',
        {
          'name': 'literal_eval',
          'kind': 'function',
          'signature': '(node_or_string)',
          'parameters': [
            {'name': 'node_or_string', 'control': 'text', 'required': true},
          ],
        },
        (message) {
          final partial = message['values']['node_or_string'] == projected;
          return {
            'result': {'1': 'Amber'},
            'display': '{\n  "1": "Amber"\n}',
            'truncated': partial,
            if (partial) 'guidance': guidance,
          };
        },
      );

      for (final input in [projected, complete]) {
        final partial = input == projected;
        await tester.enterText(find.byType(TextField).last, input);
        await _tap(tester, 'Run');
        expect(find.text(guidance), partial ? findsOneWidget : findsNothing);
        expect(
          find.textContaining('Incomplete preview'),
          partial ? findsOneWidget : findsNothing,
        );
        expect(
          find.text(partial ? 'Copy preview' : 'Copy result'),
          findsOneWidget,
        );
        expect(
          find.text('Keep result text'),
          partial ? findsNothing : findsOneWidget,
        );
        await _tap(tester, 'Inspect result · 1 key');
        await _tap(tester, '1  ·  "Amber"');
        expect(find.text(r'$["1"]'), findsOneWidget);
        expect(
          find.text(partial ? 'Copy preview value' : 'Copy value'),
          findsOneWidget,
        );
        expect(
          find.text('Keep value'),
          partial ? findsNothing : findsOneWidget,
        );
        await _tap(tester, 'Close');
      }
      expect(requests.map((m) => m['action']), ['run', 'run']);
      expect(requests.map((m) => m['values']['node_or_string']), [
        projected,
        complete,
      ]);
    },
  );

  testWidgets(
    'Adaptation explains fallback types and accepts a corrected integer default',
    (tester) async {
      const refusal =
          'Default for color must be a public JSON integer to match the library default. '
          'Leave it blank to keep the signature.';
      const fallback = 'color if color is not None else 71';
      final requests = await _open(
        tester,
        'PIL.Image',
        {
          'name': 'new',
          'kind': 'function',
          'signature': '(mode, size, color=0) -> Image',
          'returns': 'Image',
          'parameters': [
            {'name': 'mode', 'control': 'text', 'required': true},
            {'name': 'size', 'control': 'json', 'required': true},
            {
              'name': 'color',
              'control': 'text',
              'required': false,
              'default': '0',
            },
          ],
        },
        (message) {
          if (message['defaults']['color']['json'] != '71') {
            return {'error': refusal};
          }
          return {
            'review': 'corrected',
            'file': message['filename'],
            'source':
                'def new(mode: str, size: str, color: str | None = None):\n'
                '    return Image.new(mode, json.loads(size), $fallback)',
          };
        },
        external: true,
      );
      await _tap(tester, 'Adapt as Python');
      await _tap(tester, 'Generated default');
      await _tap(tester, 'Keep the original result');
      await _tap(tester, 'Parameters and defaults');
      expect(
        find.textContaining(
          'Match the type of an existing number, boolean or string, even if the function accepts other types.',
        ),
        findsOneWidget,
      );
      expect(find.text('Library default · 0'), findsOneWidget);
      final field = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Default for color',
      );
      await tester.ensureVisible(field);
      await tester.enterText(field, '"coral"');
      await tester.pumpAndSettle();
      expect(requests, isEmpty);
      await _tap(tester, 'Preview Python');
      expect(find.text(refusal), findsOneWidget);
      expect(find.text('Save new file'), findsNothing);
      expect(tester.widget<TextField>(field).controller!.text, '"coral"');
      await tester.ensureVisible(field);
      await tester.enterText(field, '71');
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(field).controller!.text, '71');
      expect(requests, hasLength(1));
      await _tap(tester, 'Preview Python');
      expect(find.text(refusal), findsNothing);
      expect(find.textContaining(fallback), findsOneWidget);
      expect(find.text('Save new file'), findsOneWidget);
      expect(requests.map((m) => m['action']), ['adapt', 'adapt']);
      expect(requests.map((m) => m['conversion']), ['raw', 'raw']);
      expect(requests.map((m) => m['defaults']), [
        {
          'color': {'json': '"coral"'},
        },
        {
          'color': {'json': '71'},
        },
      ]);
    },
  );
}
