import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late List<Data> calls;
  Completer<Data>? pending;
  bool focused(WidgetTester tester, String label) => tester
      .widgetList<TextField>(find.byType(TextField))
      .singleWhere((field) => field.decoration?.labelText == label)
      .focusNode!
      .hasFocus;

  Future<void> runShortcut(WidgetTester tester) async {
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pump();
  }

  Future<void> open(
    WidgetTester tester, {
    bool direct = false,
    bool external = false,
  }) async {
    calls = [];
    pending = null;
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          switch (message['action']) {
            case 'open':
              return {
                'explorer': <String, dynamic>{
                  'external': external,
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
              const text = {
                'name': 'string',
                'required': true,
                'control': 'text',
              };
              const textParameters = [
                text,
                {
                  'name': 'context',
                  'annotation': '_Private',
                  'default': '...',
                  'control': 'auto',
                },
              ];
              const bytes = {
                'name': 'data',
                'required': true,
                'control': 'utf8',
              };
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
                    'name': 'encode',
                    'kind': 'function',
                    'signature': '(string: str)',
                    'doc':
                        'Encode :class:`str` as ``bytes``.\n\n${'More details. ' * 20}',
                    'parameters': textParameters,
                    'variant': 0,
                    'overloads': ['(string: str)', '(data: bytes)'],
                    'variants': [
                      {
                        'signature': '(string: str)',
                        'parameters': textParameters,
                      },
                      {
                        'signature': '(data: bytes)',
                        'parameters': [bytes],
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
                    'name': 'Date.month',
                    'kind': 'property',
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
                  {
                    'name': 'style',
                    'kind': 'function',
                    'parameters': [
                      {
                        'name': 'format',
                        'control': 'choice',
                        'choices': ['short', 'long'],
                        'required': true,
                      },
                    ],
                  },
                ],
              };
            case 'run':
              if (pending != null) return pending!.future;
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
      expect(find.text('Error: Requires Windows'), findsOneWidget);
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
      expect(find.text('Error: Negative input'), findsOneWidget);
      expect(focused(tester, 'x'), isTrue);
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
    await tester.enterText(find.byType(TextField).first, 'no_match');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(focused(tester, 'Search modules'), isTrue);
    await tester.enterText(find.byType(TextField).first, 'MATH');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(focused(tester, 'Search symbols'), isTrue);
    await tester.enterText(find.byType(TextField).first, 'sqrt');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.text('Run'), findsOneWidget);
    expect(focused(tester, 'x'), isTrue);
    expect(find.text('Number  ·  Required'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('Run'), findsNothing);
    expect(calls.length, 2);
  });

  testWidgets('Ctrl+Enter runs once, Escape protects edits and returns focus', (
    tester,
  ) async {
    await open(tester, direct: true);
    expect(focused(tester, 'x'), isTrue);
    await tester.enterText(find.byType(TextField).last, '-1');
    pending = Completer<Data>();
    await runShortcut(tester);
    await runShortcut(tester);
    expect(calls.length, 3);
    expect(calls.last['values'], {'x': '-1'});
    pending!.complete({'error': 'Negative input'});
    await tester.pumpAndSettle();
    expect(focused(tester, 'x'), isTrue);
    expect(find.text('Error: Negative input'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Keep editing'));
    await tester.pumpAndSettle();
    expect(find.text('-1'), findsOneWidget);
    expect(focused(tester, 'x'), isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Discard'));
    await tester.pumpAndSettle();
    expect(focused(tester, 'Search symbols'), isTrue);
    expect(calls.length, 3);
  });

  testWidgets('choosing an overload replaces the form without running it', (
    tester,
  ) async {
    await open(tester, direct: true);
    await tester.enterText(find.byType(TextField).first, 'encode');
    await runShortcut(tester);
    expect(calls.length, 2);
    await tester.tap(find.text('encode').last);
    await tester.pumpAndSettle();
    expect(find.text('Encode str as bytes.'), findsOneWidget);
    expect(find.text('context'), findsNothing);
    await tester.ensureVisible(find.text('More options (1)'));
    await tester.tap(find.text('More options (1)'));
    await tester.pumpAndSettle();
    expect(find.text('context'), findsOneWidget);
    expect(find.textContaining('Leave blank for default'), findsOneWidget);
    expect(find.textContaining('_Private'), findsNothing);
    expect(find.textContaining('...'), findsNothing);
    await tester.enterText(find.byType(TextField).last, 'draft');
    await tester.ensureVisible(find.text('2 overloads'));
    await tester.tap(find.text('2 overloads'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('(data: bytes)'));
    await tester.tap(find.text('(data: bytes)'));
    await tester.pumpAndSettle();
    expect(focused(tester, 'data'), isTrue);
    expect(find.text('draft'), findsNothing);
    expect(find.textContaining('UTF-8 bytes'), findsOneWidget);
    expect(calls.length, 2);
    await tester.enterText(find.byType(TextField).last, 'café');
    await runShortcut(tester);
    await tester.pumpAndSettle();
    expect(calls.last, {
      'action': 'run',
      'module': 'pkg.math',
      'symbol': 'encode',
      'variant': 1,
      'values': {'data': 'café'},
    });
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
      await tester.enterText(find.byType(TextField).first, 'Dat');
      await tester.pumpAndSettle();
      await tester.tap(find.text('Date.month'));
      await tester.pumpAndSettle();
      expect(find.text('pkg.math.Date.month'), findsOneWidget);
      expect(find.text('2024'), findsOneWidget);
      await tester.tap(find.text('Date'));
      await tester.pumpAndSettle();
      expect(find.text('year'), findsOneWidget);
      expect(find.text('2024'), findsOneWidget);
      await tester.enterText(find.byType(TextField).first, 'lim');
      await tester.pumpAndSettle();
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

  testWidgets('installed code requires confirmation for every invocation', (
    tester,
  ) async {
    await open(tester, direct: true, external: true);
    expect(find.text('Installed Python libraries'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, '144');
    await runShortcut(tester);
    await tester.pumpAndSettle();
    expect(find.text('Run pkg.math.sqrt?'), findsOneWidget);
    expect(find.textContaining('account’s access to files'), findsOneWidget);
    expect(find.textContaining('sample.so'), findsWidgets);
    expect(calls.length, 2);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(calls.length, 2);
    expect(find.text('144'), findsOneWidget);
    await tester.ensureVisible(find.text('Run'));
    await tester.tap(find.text('Run'));
    await tester.pumpAndSettle();
    expect(calls.length, 2);
    await tester.tap(find.text('Import and run'));
    await tester.pumpAndSettle();
    expect(calls.last, {
      'action': 'run',
      'trust': true,
      'module': 'pkg.math',
      'symbol': 'sqrt',
      'values': {'x': '144'},
    });
    await tester.ensureVisible(find.text('Run'));
    await tester.tap(find.text('Run'));
    await tester.pumpAndSettle();
    expect(find.text('Import and run'), findsOneWidget);
    expect(calls.length, 3);
  });

  testWidgets('choice values are submitted exactly as selected', (
    tester,
  ) async {
    await open(tester, direct: true);
    await tester.enterText(find.byType(TextField).first, 'style');
    await tester.pumpAndSettle();
    await tester.tap(find.text('style').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Choose a value'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('long').last);
    await tester.pumpAndSettle();
    expect(calls.length, 2);
    await tester.ensureVisible(find.text('Run'));
    await tester.tap(find.text('Run'));
    await tester.pumpAndSettle();
    expect(calls.last['values'], {'format': 'long'});
  });

  testWidgets(
    'inspect nested results and reopen without replaying or retaining arguments',
    (tester) async {
      await open(tester, direct: true);
      await tester.enterText(find.byType(TextField).last, '144');
      pending = Completer<Data>();
      await runShortcut(tester);
      pending!.complete({
        'result': {
          'items': [1, 2],
          'total': 2,
        },
      });
      await tester.pumpAndSettle();
      await tester.tap(find.text('Inspect result · 2 keys'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('items · 2 items'));
      await tester.pumpAndSettle();
      expect(find.text('[1]  ·  2'), findsOneWidget);
      await tester.tap(find.text('Modules'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('pkg.math.sqrt'));
      await tester.tap(find.text('pkg.math.sqrt'));
      await tester.pumpAndSettle();
      expect(calls.last, {'action': 'describe', 'module': 'pkg.math'});
      expect(calls.length, 4);
      expect(find.text('144'), findsNothing);
      expect(focused(tester, 'x'), isTrue);
    },
  );
}
