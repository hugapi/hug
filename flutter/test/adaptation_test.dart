import 'package:flutter/services.dart' show LogicalKeyboardKey, SystemChannels;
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

  Future<void> enter(WidgetTester tester, String label, String value) async {
    final field = find.byWidgetPredicate(
      (w) => w is TextField && w.decoration?.labelText == label,
    );
    await tester.ensureVisible(field);
    await tester.enterText(field, value);
    await tester.pumpAndSettle();
  }

  Future<List<Data>> open(
    WidgetTester tester,
    String module,
    String hint, {
    bool save = false,
    String symbol = 'create',
    String kind = 'function',
  }) async {
    var reopens = 0;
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
                  'symbol': symbol,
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
                    'name': symbol,
                    'kind': kind,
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
              if (message.containsKey('reopen') && ++reopens == 2) {
                return {'error': 'Saved file changed.'};
              }
              return {
                'review': 'token',
                'file': message['filename'],
                'source': '# Reviewed Python',
              };
            case 'save_adapt':
              if (save) {
                return {
                  'saved': 'app.py',
                  'function': 'create',
                  'reopen': 'latest',
                };
              }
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
      expect(
        find.textContaining('omit the DataFrame index'),
        hint == 'DataFrame' ? findsOneWidget : findsNothing,
      );
      await tap(tester, 'Generated default');
      expect(find.text(label), findsWidgets);
      expect(
        find.text(hint == 'bytes' ? 'Image mode · .mode' : 'Decode ASCII'),
        findsNothing,
      );
      expect(calls.map((c) => c['action']), ['open', 'describe']);
    });
  }

  testWidgets('Image choices distinguish live work from returned data', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 740));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final calls = await open(tester, 'PIL.Image', 'Image', symbol: 'new');
    expect(find.textContaining('save it to a file'), findsOneWidget);
    await tap(tester, 'Generated default');
    await tap(tester, 'Mode, size and pixel');
    expect(find.textContaining('top-left pixel'), findsOneWidget);
    expect(calls.map((c) => c['action']), ['open', 'describe']);
    await tap(tester, 'Preview Python');
    expect(calls.last['conversion'], 'image');
    expect(calls.last['json_inputs'], isEmpty);
  });

  testWidgets(
    'DataFrame factories returning Self offer explicit table shapes',
    (tester) async {
      final calls = await open(
        tester,
        'pandas',
        'Self',
        symbol: 'DataFrame.from_records',
        kind: 'classmethod',
      );
      expect(find.textContaining('omit the DataFrame index'), findsOneWidget);
      expect(find.textContaining('.reset_index()'), findsOneWidget);
      await tap(tester, 'Generated default');
      expect(find.text('Table columns · to_dict'), findsWidgets);
      await tap(tester, 'Table rows · records');
      expect(find.textContaining('all rows as dictionaries'), findsOneWidget);
      expect(calls.map((c) => c['action']), ['open', 'describe']);
      await tap(tester, 'Preview Python');
      expect(calls.last['conversion'], 'records');
      expect(calls.last['json_inputs'], isEmpty);
    },
  );

  Future<void> noTable(
    WidgetTester tester,
    String module,
    String symbol,
    String kind,
  ) async {
    await open(tester, module, 'Self', symbol: symbol, kind: kind);
    expect(find.textContaining('omit the DataFrame index'), findsNothing);
    await tap(tester, 'Generated default');
    expect(find.text('Table rows · records'), findsNothing);
  }

  testWidgets(
    'No table inference for pandas.Series.create classmethod returning Self',
    (tester) => noTable(tester, 'pandas', 'Series.create', 'classmethod'),
  );
  testWidgets(
    'No table inference for other.DataFrame.create classmethod returning Self',
    (tester) => noTable(tester, 'other', 'DataFrame.create', 'classmethod'),
  );
  testWidgets(
    'No table inference for pandas.DataFrame.create staticmethod returning Self',
    (tester) => noTable(tester, 'pandas', 'DataFrame.create', 'staticmethod'),
  );

  testWidgets('Escape backs out of a review without saving or losing edits', (
    tester,
  ) async {
    final calls = await open(tester, 'math', 'float');
    await enter(tester, 'Filename', 'roots.py');
    await tap(tester, 'Preview Python');
    expect(find.text('Save new file'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('roots.py'), findsOneWidget);
    expect(find.text('Save new file'), findsNothing);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('Preview Python'), findsNothing);
    expect(calls.map((c) => c['action']), ['open', 'describe', 'adapt']);
  });

  testWidgets('Rechecking a changed save removes stale source and actions', (
    tester,
  ) async {
    final calls = await open(tester, 'math', 'float', save: true);
    await tap(tester, 'Preview Python');
    await tap(tester, 'Save new file');
    expect(find.text('Copy test command'), findsNothing);
    await tap(tester, 'Reopen saved Python');
    expect(find.text('# Reviewed Python'), findsOneWidget);
    expect(find.text('Copy Python'), findsOneWidget);
    await tap(tester, 'Reopen saved Python');
    expect(find.text('Saved file changed.'), findsOneWidget);
    expect(find.text('# Reviewed Python'), findsNothing);
    expect(find.text('Copy Python'), findsNothing);
    expect(find.text('Copy Studio command'), findsNothing);
    await tap(tester, 'Reopen saved Python');
    expect(find.text('Saved file changed.'), findsNothing);
    expect(find.text('Copy Studio command'), findsOneWidget);
    expect(calls.last, {'action': 'adapt', 'reopen': 'latest'});
    expect(calls.where((call) => call['action'] == 'save_adapt'), hasLength(1));
    await tester.tap(find.byIcon(Icons.arrow_back));
    await tester.pumpAndSettle();
    expect(find.text('Reopen saved Python'), findsNothing);
    expect(find.text('Adapt as Python'), findsOneWidget);
  });

  testWidgets('Offer a test command for a saved public assertion', (
    tester,
  ) async {
    final calls = await open(tester, 'math', 'float', save: true);
    await tap(tester, 'Add a public example');
    await enter(tester, 'Example inputs', '{"x":9007199254740993}');
    await enter(tester, 'Expected result', '3.0');
    await tap(tester, 'Preview Python');
    expect(calls.last['example'], {
      'inputs_json': '{"x":9007199254740993}',
      'expected_json': '3.0',
    });
    expect(find.text('Copy test command'), findsNothing);
    await tap(tester, 'Save new file');
    expect(find.text('Copy test command'), findsOneWidget);
    expect(
      find.textContaining('hug test app.py:create --interfaces --examples'),
      findsOneWidget,
    );
  });

  testWidgets('Edit, undo, preview and preserve source after a conflict', (
    tester,
  ) async {
    final calls = await open(tester, 'math', 'float');
    await enter(tester, 'Filename', 'roots.py');
    await enter(tester, 'Function name', 'root');
    await tap(tester, 'Parameters and defaults');
    await tap(tester, 'Expose flag');
    await enter(tester, 'Default for x', 'bad');
    await tap(tester, 'Preview Python');
    expect(find.textContaining('Enter valid JSON'), findsOneWidget);
    expect(calls, hasLength(2));
    await enter(tester, 'Default for x', '4.0');
    await tap(tester, 'Add a public example');
    await enter(tester, 'Example inputs', '{"x":9}');
    await enter(tester, 'Expected result', '3.0');
    await tap(tester, 'Preview Python');
    final review = calls.last;
    expect(review['omit'], ['flag']);
    expect(review['defaults'], {
      'x': {'json': '4.0'},
    });
    expect(review['function'], 'root');
    expect(review['example'], {
      'inputs_json': '{"x":9}',
      'expected_json': '3.0',
    });
    await tap(tester, 'Edit choices');
    expect(find.text('4.0'), findsOneWidget);
    expect(find.text('{"x":9}'), findsOneWidget);
    await enter(tester, 'Filename', 'changed.py');
    await tap(tester, 'Undo edits');
    await tap(tester, 'Preview Python');
    expect(calls.last, review);
    await tap(tester, 'Save new file');
    expect(calls.last, {'action': 'save_adapt', 'review': 'token'});
    expect(find.text('File already exists.'), findsOneWidget);
    expect(find.text('Copy Python'), findsOneWidget);
    expect(find.text('Edit choices'), findsOneWidget);
  });
  testWidgets('Keep the active example visible through resize and Tab wrap', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1280, 812);
    addTearDown(tester.view.reset);
    final calls = await open(tester, 'math', 'float');
    await tap(tester, 'Add a public example');
    await enter(tester, 'Example inputs', '{"x":');
    final inputs = find.widgetWithText(TextField, '{"x":');
    tester.view.physicalSize = const Size(360, 640);
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(inputs).focusNode!.hasFocus, isTrue);
    expect(tester.getRect(inputs).bottom, lessThanOrEqualTo(640));
    expect(inputs.hitTestable(), findsOneWidget);

    Future<void> tab() async {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
    }

    await tab();
    await tab();
    tester.testTextInput.enterText('3');
    await tester.pumpAndSettle();
    tester.view.physicalSize = const Size(360, 420);
    await tester.pumpAndSettle();
    final result = find.widgetWithText(TextField, '3');
    final active = tester.widget<TextField>(result);
    expect(active.decoration!.labelText, 'Expected result');
    expect(active.focusNode!.hasFocus, isTrue);
    expect(result.hitTestable(), findsOneWidget);
    expect(tester.getRect(result).bottom, lessThanOrEqualTo(420));
    await tab();
    expect(
      Focus.of(tester.element(find.text('Preview Python'))).hasFocus,
      isTrue,
    );
    final action = find.text('Try library inputs in Objects');
    for (var i = 0; i < 8 && !Focus.of(tester.element(action)).hasFocus; i++) {
      await tab();
    }
    expect(Focus.of(tester.element(action)).hasFocus, isTrue);
    expect(action.hitTestable(), findsOneWidget);
    expect(calls, hasLength(2));
  });

  testWidgets('Copy feedback leaves keyboard Save visible until activation', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(360, 420);
    addTearDown(tester.view.reset);
    final calls = await open(tester, 'math', 'float', save: true);
    await tap(tester, 'Preview Python');
    final messenger = tester.binding.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async => null,
    );
    addTearDown(
      () => messenger.setMockMethodCallHandler(SystemChannels.platform, null),
    );
    final copy = find.text('Copy Python');
    Focus.of(tester.element(copy)).requestFocus();
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    for (final label in ['Edit choices', 'Save new file']) {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      final button = find.text(label);
      expect(Focus.of(tester.element(button)).hasFocus, isTrue);
      expect(button.hitTestable(), findsOneWidget);
      expect(
        tester.getRect(button).bottom,
        lessThan(
          tester
              .getRect(find.text('Copy requested. Check the pasted text.'))
              .top,
        ),
      );
    }
    expect(calls.map((c) => c['action']), ['open', 'describe', 'adapt']);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(calls.last['action'], 'save_adapt');
  });

  testWidgets('Reveal and focus hidden invalid entries before preview', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 500);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final calls = await open(tester, 'math', 'float');
    await tap(tester, 'Parameters and defaults');
    await enter(tester, 'Default for x', 'oops');
    await tap(tester, 'Parameters and defaults');
    await tap(tester, 'Add a public example');
    await enter(tester, 'Example inputs', '[]');
    await tap(tester, 'Add a public example');
    Future<void> rejected(String label) async {
      await tap(tester, 'Preview Python');
      final field = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == label,
      );
      expect(field.hitTestable(), findsOneWidget);
      expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
      expect(tester.widget<TextField>(field).decoration!.errorText, isNotNull);
      expect(calls, hasLength(2));
    }

    await rejected('Default for x');
    await enter(tester, 'Default for x', '4');
    await rejected('Example inputs');
    await enter(tester, 'Example inputs', '{"x":9}');
    await rejected('Expected result');
    await enter(tester, 'Expected result', 'three');
    final inputs = find.widgetWithText(TextField, '{"x":9}');
    final editor = tester.element(inputs);
    await rejected('Expected result');
    expect(tester.element(inputs), same(editor));
    await enter(tester, 'Expected result', '3.0');
    await tap(tester, 'Preview Python');
    expect(calls.last['example']['expected_json'], '3.0');
    expect(calls.last['defaults']['x']['json'], '4');
  });

  testWidgets('Plain text expectations are explicit and survive undo', (
    tester,
  ) async {
    final calls = await open(tester, 'library', 'str');
    await tap(tester, 'Add a public example');
    await enter(tester, 'Example inputs', '{"x":9007199254740993}');
    await tap(tester, 'Expect plain text');
    await enter(tester, 'Expected result', '  "hi"\nfalse\\');
    await tap(tester, 'Preview Python');
    final first = calls.last;
    expect(first['example'], {
      'inputs_json': '{"x":9007199254740993}',
      'expected_json': r'"  \"hi\"\nfalse\\"',
    });
    await tap(tester, 'Edit choices');
    await tap(tester, 'Expect plain text');
    await tap(tester, 'Undo edits');
    await tap(tester, 'Preview Python');
    expect(calls.last, first);
    await tap(tester, 'Edit choices');
    await enter(tester, 'Expected result', '');
    await tap(tester, 'Preview Python');
    expect(calls.last['example']['expected_json'], '""');
    await tap(tester, 'Edit choices');
    await enter(tester, 'Expected result', 'false');
    await tap(tester, 'Preview Python');
    expect(calls.last['example']['expected_json'], '"false"');
    await tap(tester, 'Edit choices');
    await tap(tester, 'Expect plain text');
    await tap(tester, 'Preview Python');
    expect(calls.last['example']['expected_json'], 'false');
  });
}
