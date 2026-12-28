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
    bool starters = false,
    bool docs = false,
    bool workspace = false,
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
                  'workspace': workspace,
                  if (!external)
                    'reviewed': {
                      'pkg.math': ['sqrt', 'obsolete'],
                    },
                  'module': direct ? 'pkg.math' : '',
                  'symbol': direct ? 'sqrt' : '',
                  'modules': [
                    if (starters) ...[
                      {'name': 'math', 'kind': 'extension'},
                      {'name': 'statistics', 'kind': 'module'},
                      {'name': 'collections', 'kind': 'package'},
                    ],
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
                'name': message['module'],
                if (external && message['module'] == 'pkg')
                  'children': [
                    {'name': 'pkg.extra', 'kind': 'package'},
                  ],
                if (external && message['module'] == 'pkg.extra')
                  'children': [
                    {'name': 'pkg.extra.leaf', 'kind': 'source'},
                  ],
                'symbols': [
                  if (message['module'] == 'statistics' ||
                      message['module'] == 'collections')
                    {
                      'name': message['module'] == 'statistics'
                          ? 'mean'
                          : 'Counter',
                      'kind': message['module'] == 'statistics'
                          ? 'function'
                          : 'class',
                      'parameters': [
                        {
                          'name': message['module'] == 'statistics'
                              ? 'data'
                              : 'iterable',
                          'control': 'auto',
                          'required': true,
                        },
                      ],
                    },
                  if (workspace)
                    {
                      'name': 'Range.pick',
                      'kind': 'method',
                      'parameters': [
                        {
                          'name': 'start',
                          'required': true,
                          'control': 'integer',
                        },
                        {'name': 'end', 'required': true, 'control': 'integer'},
                        {'name': 'new.seed', 'control': 'auto'},
                        {'name': 'new.mode', 'control': 'text'},
                      ],
                    },
                  {
                    'name': 'sqrt',
                    if (docs) ...{
                      'doc': 'Return the square root of x.',
                      'doc_examples': '>>> sqrt(144)\n12.0',
                    },
                    'kind': 'function',
                    'signature': '(x: Scalar)',
                    'defined_in': 'pkg.core',
                    'return_type': {
                      'structures': {
                        'pkg.Answer': {
                          'kind': 'TypedDict',
                          'fields': {'total': 'float'},
                        },
                        'pkg.Unit': {
                          'kind': 'Enum',
                          'members': ['FIRST', 'SECOND'],
                        },
                      },
                    },
                    'source': 'typeshed',
                    'parameters': [
                      {
                        'name': 'x',
                        'required': true,
                        'control': 'number',
                        'resolved': 'float',
                        'aliases': [
                          {'name': 'pkg.Scalar', 'source': 'stub'},
                        ],
                      },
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
                    'name': 'combine',
                    'kind': 'function',
                    'parameters': [
                      {
                        'name': 'args',
                        'control': 'json',
                        'kind': 'VAR_POSITIONAL',
                      },
                      {'name': 'count', 'control': 'integer', 'required': true},
                    ],
                  },
                  {
                    'name': 'browse',
                    'kind': 'function',
                    'signature': '() -> None',
                    'reason': 'Not reviewed',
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

  testWidgets('root search opens a reviewed declaration without a call', (
    tester,
  ) async {
    await open(tester);
    await tester.enterText(find.byType(TextField).first, 'SQRT');
    await tester.pumpAndSettle();
    expect(find.text('pkg.math.sqrt'), findsOneWidget);
    expect(calls.length, 1);
    await tester.tap(find.text('pkg.math.sqrt'));
    await tester.pumpAndSettle();
    expect(find.text('Run'), findsOneWidget);
    expect(calls.last, {'action': 'describe', 'module': 'pkg.math'});
    expect(calls.length, 2);
  });

  Future<void> tapLabel(WidgetTester tester, String label) async {
    final button = find.text(label);
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
  }

  testWidgets('mean rows keep numeric spelling and wait for Run', (
    tester,
  ) async {
    await open(tester, starters: true);
    await tapLabel(tester, 'Try statistics.mean');
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.text('10'), findsOneWidget);
    await tester.enterText(find.byType(TextFormField).at(1), '3,4');
    await tapLabel(tester, 'Apply');
    expect(find.textContaining('Enter one value'), findsOneWidget);
    await tester.enterText(
      find.byType(TextFormField).at(1),
      '2.000000000000000001e+3',
    );
    await tapLabel(tester, 'Apply');
    expect(focused(tester, 'data'), isTrue);
    expect(calls.length, 2);
    await runShortcut(tester);
    expect(calls.last['values'], {'data': '[10, 2.000000000000000001e+3, 30]'});
  });

  testWidgets('narrow Counter keeps plain text until explicit replacement', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await open(tester, starters: true);
    await tapLabel(tester, 'Try an example');
    await tapLabel(tester, 'Try collections.Counter');
    await tapLabel(tester, 'Edit as rows');
    await tapLabel(tester, 'New list of words');
    await tester.enterText(find.byType(TextFormField), 'red');
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('aba'), findsOneWidget);
    await tapLabel(tester, 'Edit as rows');
    await tapLabel(tester, 'New list of words');
    await tester.enterText(find.byType(TextFormField), '007');
    await tapLabel(tester, 'Add text');
    await tester.enterText(find.byType(TextFormField).last, 'red');
    await tapLabel(tester, 'Apply');
    expect(find.text('["007","red"]'), findsOneWidget);
    expect(calls.length, 2);
  });

  testWidgets(
    'object rows preserve nested source, escapes and duplicate keys',
    (tester) async {
      await open(tester, starters: true);
      await tapLabel(tester, 'Try collections.Counter');
      final input = find.byType(TextField).last;
      const raw = r'  {"x":[9007199254740993,{"x":"a\",b"}], "x":2} ';
      await tester.enterText(input, raw);
      await tapLabel(tester, 'Edit as rows');
      expect(find.byType(TextFormField), findsNWidgets(2));
      await tapLabel(tester, 'Apply');
      expect(find.text(raw), findsOneWidget);
      await tapLabel(tester, 'Edit as rows');
      await tester.enterText(find.byType(TextFormField).last, '"y":3');
      await tapLabel(tester, 'Apply');
      expect(find.text(raw.replaceFirst('"x":2', '"y":3')), findsOneWidget);
      expect(calls.length, 2);
    },
  );

  testWidgets('JSON array editor leaves malformed input available for repair', (
    tester,
  ) async {
    await open(tester, direct: true);
    await tester.enterText(find.byType(TextField).first, 'combine');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    final args = find.byType(TextField).at(1);
    await tester.enterText(args, '[1,');
    await tapLabel(tester, 'Edit as rows');
    expect(find.textContaining('Check JSON at character'), findsOneWidget);
    expect(find.text('Apply'), findsNothing);
    await tapLabel(tester, 'Cancel');
    expect(find.text('[1,'), findsOneWidget);
    await tester.enterText(args, '[1,2]');
    await tapLabel(tester, 'Edit as rows');
    await tester.tap(find.byTooltip('Remove row 1'));
    await tester.pumpAndSettle();
    await tapLabel(tester, 'Apply');
    expect(find.text('[2]'), findsOneWidget);
    expect(calls.length, 2);
  });

  testWidgets('installed package traversal discovers one level at a time', (
    tester,
  ) async {
    await open(tester, external: true);
    for (final name in ['pkg', 'pkg.extra']) {
      await tapLabel(tester, name);
      final field = find.widgetWithText(
        TextField,
        'Search symbols and modules',
      );
      await tester.enterText(field, name == 'pkg' ? 'extra' : 'leaf');
      await tester.pumpAndSettle();
    }
    await tapLabel(tester, 'pkg.extra.leaf');
    expect(calls, [
      {'action': 'open'},
      for (final name in ['pkg', 'pkg.extra', 'pkg.extra.leaf'])
        {'action': 'describe', 'module': name},
    ]);
  });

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

  testWidgets('first optional constructor field stays in the main form', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(1280, 812));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await open(tester, direct: true, workspace: true);
    await tapLabel(tester, 'Range.pick');
    expect(focused(tester, 'start'), isTrue);
    expect(find.text('new.seed'), findsOneWidget);
    expect(find.text('new.mode'), findsNothing);
    expect(find.text('More options (1)'), findsOneWidget);
    for (final (field, value) in [
      ('start', '3'),
      ('end', '5'),
      ('new.seed', 'seed'),
    ]) {
      if (field != 'start') {
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pumpAndSettle();
      }
      expect(focused(tester, field), isTrue);
      tester.testTextInput.enterText(value);
      await tester.pumpAndSettle();
    }
    expect(calls.length, 2);
    await runShortcut(tester);
    await tester.pumpAndSettle();
    expect(calls.last['values'], {
      'start': '3',
      'end': '5',
      'new.seed': 'seed',
    });
  });

  testWidgets('Modules returns focus without reusing its button for Objects', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(1280, 812));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await open(tester, direct: true, workspace: true);
    final objects = tester.element(find.text('Objects'));
    await tapLabel(tester, 'Modules');
    expect(tester.element(find.text('Objects')), same(objects));
    expect(focused(tester, 'Search modules'), isTrue);
    expect(calls.length, 2);
  });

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

  testWidgets('Run omits blank optional inputs and keeps required text', (
    tester,
  ) async {
    await open(tester, direct: true);
    await tester.enterText(find.byType(TextField).first, 'encode');
    await tester.tap(find.text('encode').last);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('More options (1)'));
    await tester.tap(find.text('More options (1)'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, 'draft');
    await tester.enterText(find.byType(TextField).last, '');
    await runShortcut(tester);
    await tester.pumpAndSettle();
    expect(calls.last['values'], {'string': ''});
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

  testWidgets(
    'external docstring labels and examples preserve input without running',
    (tester) async {
      await open(tester, direct: true, external: true, docs: true);
      final label = find.text('Return the square root of x.');
      expect(label, findsOneWidget);
      expect(find.textContaining('>>>'), findsNothing);
      await tester.enterText(find.byType(TextField).last, '144');
      await tester.ensureVisible(find.byTooltip('Hide docstring'));
      await tester.tap(find.byTooltip('Hide docstring'));
      await tester.pumpAndSettle();
      expect(label, findsNothing);
      await tester.tap(find.byTooltip('Show docstring'));
      await tester.pumpAndSettle();
      expect(label, findsOneWidget);
      await tester.tap(find.text('Docstring examples'));
      await tester.pumpAndSettle();
      expect(find.textContaining('>>> sqrt(144)'), findsOneWidget);
      expect(find.text('144'), findsOneWidget);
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
    expect(find.textContaining('Defined in  ·  pkg.core'), findsOneWidget);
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

  testWidgets('examples open editable drafts on wide and narrow screens', (
    tester,
  ) async {
    await open(tester, starters: true);
    await tester.tap(find.text('Try math.sqrt'));
    await tester.pumpAndSettle();
    expect(find.text('144'), findsOneWidget);
    expect(focused(tester, 'x'), isTrue);
    await tester.enterText(find.byType(TextField).last, '81');
    await tester.tap(find.text('Modules'));
    tester.view.physicalSize = const Size(360, 600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Try an example'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Try math.sqrt'));
    await tester.pumpAndSettle();
    expect(find.text('144'), findsOneWidget);
    expect(calls.map((call) => call['action']), [
      'open',
      'describe',
      'describe',
    ]);
  });

  testWidgets(
    'runnable filter and keyboard search leave the active draft intact',
    (tester) async {
      await open(tester, direct: true);
      await tester.enterText(find.byType(TextField).last, '81');
      await tester.tap(find.text('Runnable only'));
      await tester.pumpAndSettle();
      expect(find.text('unsupported'), findsNothing);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pumpAndSettle();
      expect(focused(tester, 'Search symbols'), isTrue);
      await tester.enterText(find.byType(TextField).first, 'unsupported');
      await tester.pumpAndSettle();
      expect(find.text('No matches'), findsOneWidget);
      await tester.tap(find.text('Runnable only'));
      await tester.pumpAndSettle();
      expect(find.text('unsupported'), findsNWidgets(2));
      expect(find.text('81'), findsOneWidget);
      expect(calls.length, 2);
    },
  );

  testWidgets('navigate from class to members without losing narrow drafts', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await open(tester, direct: true);
    await tester.tap(find.byTooltip('Back'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'Date');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), '2024');
    for (final item in [
      'Date.isoformat · method',
      'Date.month · property',
      'Date · class',
    ]) {
      await tester.tap(find.text('Explore Date (2)'));
      await tester.pumpAndSettle();
      await tester.tap(find.text(item));
      await tester.pumpAndSettle();
      expect(find.text('2024'), findsOneWidget);
      expect(
        focused(tester, item.endsWith('class') ? 'year' : 'new.year'),
        isTrue,
      );
    }
    expect(calls.length, 2);
  });

  testWidgets(
    'JSON feedback is local and Python errors focus the named field',
    (tester) async {
      await open(tester, direct: true);
      await tester.enterText(find.byType(TextField).first, 'combine');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      final args = find.byType(TextField).at(1);
      for (final (input, hint) in [
        ('[', 'Check JSON at character 2'),
        ('{}', 'Use a JSON array'),
        ('[9007199254740993]', 'Valid JSON syntax'),
      ]) {
        await tester.enterText(args, input);
        await tester.tap(find.byTooltip('Check JSON for args'));
        await tester.pumpAndSettle();
        expect(find.textContaining(hint), findsOneWidget);
        expect(focused(tester, 'args'), isTrue);
        expect(calls.length, 2);
      }
      pending = Completer<Data>();
      await runShortcut(tester);
      pending!.complete({'error': 'ValueError: count is required.'});
      await tester.pumpAndSettle();
      expect(calls.last['values'], {'count': '', 'args': '[9007199254740993]'});
      expect(focused(tester, 'count'), isTrue);
      expect(find.text('[9007199254740993]'), findsOneWidget);
    },
  );
  testWidgets(
    'declaration shows type evidence and eligible wrapper hints stay inert',
    (tester) async {
      await open(tester, direct: true);
      await tester.tap(find.text('Python signature'));
      await tester.pumpAndSettle();
      for (final line in [
        '(x: Scalar)',
        'x resolves to float',
        'pkg.Scalar (stub)',
        'pkg.Answer (TypedDict)',
        'total: float',
        'FIRST, SECOND',
      ]) {
        expect(find.textContaining(line), findsOneWidget);
      }
      await tester.enterText(find.byType(TextField).first, 'browse');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(
        find.textContaining('hug adapt pkg.math.browse --preview'),
        findsOneWidget,
      );
      expect(find.text('Run'), findsNothing);
      expect(calls.length, 2);
    },
  );

  testWidgets(
    'keep the exact display, fill a different form, then forget without replay',
    (tester) async {
      await open(tester, direct: true);
      await tester.enterText(find.byType(TextField).last, '144');
      pending = Completer<Data>();
      await runShortcut(tester);
      pending!.complete({
        'display': '[9007199254740993]',
        'result': [9007199254740992],
      });
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Keep result text'));
      await tester.tap(find.text('Keep result text'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first, 'combine');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      await tester.tap(
        find.byTooltip('Replace args with text from pkg.math.sqrt'),
      );
      await tester.pumpAndSettle();
      expect(find.text('[9007199254740993]'), findsOneWidget);
      expect(focused(tester, 'args'), isTrue);
      await tester.tap(find.byTooltip('Forget result from pkg.math.sqrt'));
      await tester.pumpAndSettle();
      expect(
        find.byTooltip('Replace args with text from pkg.math.sqrt'),
        findsNothing,
      );
      expect(find.text('[9007199254740993]'), findsOneWidget);
      expect(calls.length, 3);
    },
  );
  Future<void> present(WidgetTester tester, Data reply) async {
    await open(tester, direct: true);
    await tester.enterText(find.byType(TextField).last, '144');
    pending = Completer<Data>();
    await runShortcut(tester);
    pending!.complete(reply);
    await tester.pumpAndSettle();
  }

  Future<void> press(WidgetTester tester, LogicalKeyboardKey key) async {
    await tester.sendKeyEvent(key);
    await tester.pumpAndSettle();
  }

  Future<void> tapText(WidgetTester tester, String text) async {
    final item = find.text(text);
    await tester.ensureVisible(item);
    await tester.pumpAndSettle();
    await tester.tap(item);
    await tester.pumpAndSettle();
  }

  testWidgets(
    'keyboard inspection keeps one value and its escaped path locally',
    (tester) async {
      await present(tester, {
        'result': {
          'a.b"': ['hello'],
        },
      });
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyI);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pumpAndSettle();
      await press(tester, LogicalKeyboardKey.enter);
      expect(find.text('a.b" · 1 item'), findsOneWidget);
      await press(tester, LogicalKeyboardKey.tab);
      await press(tester, LogicalKeyboardKey.enter);
      expect(find.text('[0]  ·  "hello"'), findsOneWidget);
      await press(tester, LogicalKeyboardKey.tab);
      await press(tester, LogicalKeyboardKey.tab);
      await press(tester, LogicalKeyboardKey.enter);
      const path = r'$["a.b\""][0]';
      expect(find.text(path), findsOneWidget);
      await press(tester, LogicalKeyboardKey.escape);
      expect(find.text(path), findsNothing);
      await tapText(tester, '[0]  ·  "hello"');
      await tapText(tester, 'Keep value');
      await tester.tap(
        find.byTooltip('Replace x with text from pkg.math.sqrt · $path'),
      );
      await tester.pumpAndSettle();
      expect(find.text('hello'), findsOneWidget);
      expect(calls.length, 3);
    },
  );

  testWidgets(
    'preview permits explicit copy but never reuse, even inside arrays',
    (tester) async {
      final copied = <String>[];
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        (call) async {
          if (call.method == 'Clipboard.setData') {
            copied.add(call.arguments['text']);
          }
          return null;
        },
      );
      await present(tester, {
        'result': [
          [1, 2],
          [3, 4],
        ],
        'truncated': true,
        'guidance': 'Review a wrapper with hug adapt pkg.fn --preview.',
      });
      expect(find.textContaining('hug adapt pkg.fn --preview'), findsOneWidget);
      expect(find.text('Keep result text'), findsNothing);
      await tapText(tester, 'Inspect result · 2 items');
      expect(find.text('Displayed rows × columns · 2 × 2'), findsOneWidget);
      await tapText(tester, '[1] · 2 items');
      await tapText(tester, r'View $[1]');
      expect(find.text('Keep value'), findsNothing);
      expect(copied, isEmpty);
      await tapText(tester, 'Copy path');
      await tapText(tester, r'View $[1]');
      await tapText(tester, 'Copy preview value');
      expect(copied, [r'$[1]', '[3,4]']);
      expect(calls.length, 3);
    },
  );

  testWidgets('narrow date text preserves precision and offset', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(375, 720));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await present(tester, {'result': '2026-02-28T09:08:07.120000-07:00'});
    await tapText(tester, 'Inspect date text');
    expect(find.text('Time  ·  "09:08:07.120000"'), findsOneWidget);
    await tapText(tester, 'Offset  ·  "-07:00"');
    expect(find.text('text.Offset'), findsOneWidget);
    await tapText(tester, 'Close');
    expect(calls.length, 3);
  });

  testWidgets(
    'bytes use only supplied metadata and handle denied clipboard access',
    (tester) async {
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        (call) async {
          if (call.method == 'Clipboard.setData') {
            throw PlatformException(code: 'denied');
          }
          return null;
        },
      );
      await present(tester, {
        'result': r"b'\xff'",
        'bytes': {'length': 1, 'hex': 'ff'},
      });
      await tapText(tester, 'Inspect bytes · 1 byte');
      expect(
        find.text('No UTF-8 text for the displayed bytes.'),
        findsOneWidget,
      );
      await tapText(tester, 'Hex  ·  "ff"');
      await tapText(tester, 'Copy value');
      expect(find.textContaining('Clipboard unavailable'), findsOneWidget);
      expect(calls.length, 3);
    },
  );

  testWidgets('UTF-8 is distinct from byte representation', (tester) async {
    await present(tester, {
      'result': "b'hi'",
      'bytes': {'length': 2, 'hex': '6869', 'utf8': 'hi'},
    });
    await tapText(tester, 'Inspect bytes · 2 bytes');
    await tapText(tester, 'UTF-8  ·  "hi"');
    await tapText(tester, 'Keep value');
    await tester.tap(
      find.byTooltip('Replace x with text from pkg.math.sqrt · bytes.utf8'),
    );
    await tester.pumpAndSettle();
    expect(find.text('hi'), findsOneWidget);
    expect(calls.length, 3);
  });

  testWidgets('rounded numbers cannot be kept through a nested parent', (
    tester,
  ) async {
    const display = '[[12345678901234567890123]]';
    await present(tester, {
      'result': [
        [1.2345678901234568e22],
      ],
      'display': display,
    });
    await tapText(tester, 'Inspect result · 1 item');
    await tapText(tester, '[0] · 1 item');
    await tapText(tester, r'View $[0]');
    expect(find.textContaining('exact Python number'), findsOneWidget);
    expect(find.text('Copy value'), findsNothing);
    expect(find.text('Keep value'), findsNothing);
    await tapText(tester, 'Close');
    await tapText(tester, 'Keep result text');
    await tester.tap(find.byTooltip('Replace x with text from pkg.math.sqrt'));
    await tester.pumpAndSettle();
    expect(find.text(display), findsOneWidget);
    expect(calls.length, 3);
  });
}
