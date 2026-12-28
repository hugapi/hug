import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  Future<void> tap(WidgetTester tester, String text) async {
    final button = find.text(text).last;
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  Future<List<Data>> open(
    WidgetTester tester,
    String module,
    String hint,
  ) async {
    final calls = <Data>[];
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          switch (message['action']) {
            case 'open':
              return {
                'explorer': <String, dynamic>{
                  'module': module,
                  'symbol': 'create',
                  'workspace': true,
                  'external': true,
                  'modules': [
                    {'name': module, 'kind': 'module'},
                  ],
                },
              };
            case 'describe':
              return {
                'name': module,
                'symbols': [
                  {
                    'name': 'create',
                    'kind': 'function',
                    'signature': '(x: float, flag: bool = False) -> $hint',
                    'returns': hint,
                    'parameters': [
                      {'name': 'x', 'required': true, 'control': 'number'},
                      {
                        'name': 'flag',
                        'required': false,
                        'default': 'False',
                        'control': 'boolean',
                      },
                    ],
                  },
                ],
              };
            case 'adapt':
              return {
                'review': 'token',
                'file': message['filename'],
                'source': '# Reviewed Python',
              };
            case 'save_adapt':
              return {'error': 'File already exists.'};
            default:
              throw StateError('Unexpected action');
          }
        },
      ),
    );
    await tester.pumpAndSettle();
    await tap(tester, 'Adapt as Python');
    return calls;
  }

  for (final (module, hint, label) in [
    ('PIL.Image', 'Image', 'Image dimensions · .size'),
    ('idna', 'bytes', 'Decode UTF-8'),
    ('pandas', 'DataFrame', 'Table columns · to_dict'),
    ('numpy', 'NDArray[Any]', 'Array values · tolist'),
  ]) {
    testWidgets('Only relevant conversions for $hint', (tester) async {
      final calls = await open(tester, module, hint);
      await tap(tester, 'Generated default');
      expect(find.text(label), findsWidgets);
      expect(
        find.text(hint == 'bytes' ? 'Image mode · .mode' : 'Decode ASCII'),
        findsNothing,
      );
      expect(calls.map((c) => c['action']), ['open', 'describe']);
    });
  }

  testWidgets('Edit, undo, preview and preserve source after a conflict', (
    tester,
  ) async {
    final calls = await open(tester, 'math', 'float');
    Future<void> enter(String label, String value) async {
      final field = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == label,
      );
      await tester.ensureVisible(field);
      await tester.enterText(field, value);
      await tester.pumpAndSettle();
    }

    await enter('Filename', 'roots.py');
    await enter('Function name', 'root');
    await tap(tester, 'Parameters and defaults');
    await tap(tester, 'Expose flag');
    await enter('Default for x', 'bad');
    await tap(tester, 'Preview Python');
    expect(find.textContaining('Enter valid JSON'), findsOneWidget);
    expect(calls, hasLength(2));
    await enter('Default for x', '4.0');
    await tap(tester, 'Add a public example');
    await enter('Example inputs', '{"x":9}');
    await enter('Expected result', '3.0');
    await tap(tester, 'Preview Python');
    final review = calls.last;
    expect(review['omit'], ['flag']);
    expect(review['defaults'], {'x': 4.0});
    expect(review['function'], 'root');
    expect(review['example'], {
      'inputs': {'x': 9},
      'expected': 3.0,
    });
    await tap(tester, 'Edit choices');
    await enter('Filename', 'changed.py');
    await tap(tester, 'Undo edits');
    await tap(tester, 'Preview Python');
    expect(calls.last, review);
    await tap(tester, 'Save new file');
    expect(calls.last, {'action': 'save_adapt', 'review': 'token'});
    expect(find.text('File already exists.'), findsOneWidget);
    expect(find.text('Copy Python'), findsOneWidget);
    expect(find.text('Edit choices'), findsOneWidget);
  });
}
