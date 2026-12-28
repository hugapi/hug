import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late List<Data> calls;
  Future<void> open(WidgetTester tester, {bool direct = false}) async {
    calls = [];
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          switch (message['action']) {
            case 'open':
              return {
                'explorer': <String, dynamic>{
                  'module': direct ? 'pkg.math' : '',
                  'symbol': direct ? 'sqrt' : '',
                  'modules': [
                    {'name': 'pkg', 'kind': 'package'},
                    {
                      'name': 'pkg.math',
                      'kind': 'extension',
                      'origin': 'sample.so',
                    },
                    {
                      'name': 'missing',
                      'kind': 'unavailable',
                      'available': false,
                      'reason': 'Requires Windows',
                    },
                  ],
                },
              };
            case 'describe':
              return {
                'name': 'pkg.math',
                'symbols': [
                  {
                    'name': 'sqrt',
                    'kind': 'function',
                    'signature': '(x: float)',
                    'source': 'typeshed',
                    'parameters': [
                      {'name': 'x', 'required': true, 'control': 'number'},
                      {
                        'name': 'verbose',
                        'required': false,
                        'control': 'boolean',
                        'default': 'False',
                      },
                    ],
                  },
                  {
                    'name': 'unsupported',
                    'kind': 'method',
                    'reason': 'No static signature',
                  },
                  {
                    'name': 'Date',
                    'kind': 'class',
                    'parameters': [
                      {'name': 'year', 'required': true, 'control': 'integer'},
                    ],
                  },
                  {
                    'name': 'Date.isoformat',
                    'kind': 'method',
                    'parameters': [
                      {
                        'name': 'new.year',
                        'required': true,
                        'control': 'integer',
                      },
                    ],
                  },
                  {
                    'name': 'limit',
                    'kind': 'constant',
                    'value': '999',
                    'reason': 'Read only',
                  },
                ],
              };
            case 'run':
              return message['values']['x'] == '144'
                  ? {
                      'result': [12.0],
                      'truncated': true,
                    }
                  : {'error': 'Negative input'};
            default:
              throw StateError('Unexpected action');
          }
        },
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets(
    'search and package traversal are inert, unsupported items explain why',
    (tester) async {
      await open(tester);
      await tester.tap(find.text('missing'));
      await tester.pumpAndSettle();
      expect(find.text('Requires Windows'), findsOneWidget);
      await tester.tap(find.byTooltip('Browse pkg submodules'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('pkg.math'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first, 'uns');
      await tester.pumpAndSettle();
      await tester.tap(find.text('unsupported'));
      await tester.pumpAndSettle();
      expect(find.text('No static signature'), findsOneWidget);
      expect(find.text('Run'), findsNothing);
      expect(calls, [
        {'action': 'open'},
        {'action': 'describe', 'module': 'pkg.math'},
      ]);
    },
  );

  testWidgets(
    'direct launch preserves draft on failure, reflows and returns to modules',
    (tester) async {
      await open(tester, direct: true);
      expect(calls.length, 2);
      await tester.enterText(find.byType(TextField).last, '-1');
      await tester.ensureVisible(find.text('Run'));
      await tester.tap(find.text('Run'));
      await tester.pumpAndSettle();
      expect(find.text('Negative input'), findsOneWidget);
      expect(calls.last, {
        'action': 'run',
        'module': 'pkg.math',
        'symbol': 'sqrt',
        'values': {'x': '-1'},
      });
      await tester.binding.setSurfaceSize(const Size(360, 680));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpAndSettle();
      expect(find.text('-1'), findsOneWidget);
      await tester.enterText(find.byType(TextField).last, '144');
      await tester.ensureVisible(find.text('Run'));
      await tester.tap(find.text('Run'));
      await tester.pumpAndSettle();
      expect(find.text('Result (truncated)\n[\n  12.0\n]'), findsOneWidget);
      await tester.tap(find.text('Modules'));
      await tester.pumpAndSettle();
      expect(find.text('Search modules'), findsOneWidget);
      expect(calls.length, 4);
    },
  );

  testWidgets('keyboard selection opens a form without running it', (
    tester,
  ) async {
    await open(tester);
    await tester.enterText(find.byType(TextField).first, 'MATH');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'sqrt');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.text('Run'), findsOneWidget);
    await tester.tap(find.byType(TextField).last);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('Run'), findsNothing);
    expect(calls.length, 2);
  });

  testWidgets(
    'filters, visible constructor reuse and constants do not call Python',
    (tester) async {
      await open(tester);
      await tester.tap(find.text('extension · 1'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('pkg.math'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Date'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).last, '2024');
      await tester.tap(find.text('Date.isoformat'));
      await tester.pumpAndSettle();
      expect(find.text('new.year'), findsOneWidget);
      expect(find.text('2024'), findsOneWidget);
      await tester.tap(find.text('limit'));
      await tester.pumpAndSettle();
      expect(find.text('999'), findsOneWidget);
      expect(find.text('Run'), findsNothing);
      await tester.tap(find.text('Modules'));
      await tester.pumpAndSettle();
      expect(find.text('Recently viewed'), findsOneWidget);
      expect(calls.length, 2);
    },
  );
}
