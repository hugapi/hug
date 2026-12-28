import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  late List<Data> calls;
  String revision = 'one';
  bool missing = false;
  Future<void> open(WidgetTester tester, double width) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = Size(width, 700);
    addTearDown(tester.view.reset);
    calls = [];
    revision = 'one';
    missing = false;
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          switch (message['action']) {
            case 'open':
              return {
                'explorer': <String, dynamic>{
                  'workspace': true,
                  'module': 'math',
                  'symbol': 'sqrt',
                  'modules': [
                    {'name': 'math', 'kind': 'extension'},
                  ],
                },
              };
            case 'catalog':
              return {
                'workspace': true,
                'modules': [
                  {'name': 'math', 'kind': 'extension'},
                ],
              };
            case 'describe':
              return {
                'name': 'math',
                'symbols': [
                  {
                    'name': 'sqrt',
                    'kind': 'function',
                    'signature': '(x)',
                    'parameters': [
                      {'name': 'x', 'required': true, 'control': 'number'},
                    ],
                  },
                ],
              };
            case 'run':
              return {'result': 12.0};
            case 'launcher':
              if (message.containsKey('query')) {
                return {
                  'matches': [
                    {
                      'module': 'ticket',
                      'name': 'fare',
                      'doc': 'Estimate cost.',
                    },
                  ],
                  'skipped': 0,
                  'truncated': false,
                };
              }
              if (message.containsKey('module')) {
                if (missing) return {'error': 'Selection unavailable.'};
                final name = message['name'];
                return {
                  'revision': revision,
                  'modules': [],
                  'functions': [
                    {'name': 'fare', 'doc': 'Estimate cost.'},
                  ],
                  'warnings': [],
                  'doc': 'Estimate cost.',
                  'origin': '${message["module"]}.$name',
                  'signature': '(distance: int)',
                  'examples': [
                    {'name': 'Nearby', 'inputs': '{"distance":12}'},
                  ],
                  'fields': [
                    {
                      'name': 'distance',
                      'control': 'number',
                      'type': 'int',
                      'required': true,
                    },
                  ],
                  'commands': {
                    'Desktop': name == ''
                        ? 'hug ui ticket.py'
                        : 'hug ui ticket.py:$name',
                  },
                };
              }
              return {
                if (calls.any((item) => item['action'] == 'create_project'))
                  'saved_functions': [
                    {'module': 'hello_hug', 'name': 'greet'},
                  ],
                'projects': [
                  {'name': 'ticket', 'command': 'hug ui ticket.py'},
                  {'name': 'cart', 'command': 'hug ui cart.py'},
                ],
                'create': 'def greet(): pass',
                'file': 'hello_hug.py',
                'review': 'opaque',
                'docs': 'Help text',
              };
            case 'create_project':
              return {'saved': 'hello_hug.py'};
            case 'packages':
              return {
                'packages': [
                  {
                    'name': 'Pillow',
                    'roots': ['PIL'],
                  },
                ],
              };
            default:
              throw StateError('unexpected request');
          }
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(calls.map((c) => c['action']), ['open', 'describe']);
  }

  Future<void> tap(WidgetTester tester, String label) async {
    final target = find.text(label).last;
    await tester.ensureVisible(target);
    await tester.pumpAndSettle();
    await tester.tap(target);
    await tester.pumpAndSettle();
  }

  testWidgets('returning to the library focuses the existing search field', (
    tester,
  ) async {
    await open(tester, 1280);
    await tap(tester, 'Launcher');
    await tap(tester, 'Python standard library');
    final search = tester.widget<TextField>(
      find.widgetWithText(TextField, 'Search modules'),
    );
    expect(search.focusNode!.hasFocus, isTrue);
    expect(calls.last, {'action': 'catalog', 'target': 'stdlib'});
  });

  testWidgets('narrow direct form keeps launcher and inert examples', (
    tester,
  ) async {
    await open(tester, 375);
    await tester.tap(find.byTooltip('Launcher'));
    await tester.pumpAndSettle();
    await tap(tester, 'Examples');
    await tap(tester, 'math.sqrt');
    expect(find.text('144'), findsOneWidget);
    expect(calls.map((c) => c['action']), [
      'open',
      'describe',
      'launcher',
      'describe',
    ]);
    await tester.tap(find.byTooltip('Launcher'));
    await tester.pumpAndSettle();
    await tap(tester, 'Installed packages');
    expect(find.text('import PIL'), findsOneWidget);
  });

  testWidgets('recent functions never refill or replay arguments', (
    tester,
  ) async {
    await open(tester, 375);
    await tester.enterText(find.byType(TextField).last, '144');
    await tap(tester, 'Run');
    await tester.tap(find.byTooltip('Launcher'));
    await tester.pumpAndSettle();
    await tap(tester, 'Recent functions');
    await tap(tester, 'math.sqrt');
    await tap(tester, 'Keep editing');
    expect(find.text('144'), findsOneWidget);
    await tester.tap(find.byTooltip('Launcher'));
    await tester.pumpAndSettle();
    await tap(tester, 'Recent functions');
    await tap(tester, 'math.sqrt');
    await tap(tester, 'Discard');
    expect(find.text('144'), findsNothing);
    expect(calls.where((m) => m['action'] == 'run'), hasLength(1));
    expect(calls.last, {'action': 'describe', 'module': 'math'});
  });

  testWidgets('keyboard launcher, scoped app search and reviewed save', (
    tester,
  ) async {
    await open(tester, 1100);
    await tester.sendKeyDownEvent(LogicalKeyboardKey.altLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyL);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.altLeft);
    await tester.pumpAndSettle();
    await tap(tester, 'Current project and saved apps');
    await tester.enterText(
      find.widgetWithText(TextField, 'Search current project'),
      'tic',
    );
    await tester.pumpAndSettle();
    expect(find.text('cart'), findsNothing);
    await tap(tester, 'ticket');
    expect(find.text('hug ui ticket.py'), findsOneWidget);
    await tap(tester, 'fare');
    expect(find.text('Required · int · number'), findsOneWidget);
    await tap(tester, 'Back');
    await tap(tester, 'Back');
    await tap(tester, 'Current project and saved apps');
    await tap(tester, 'Recent projects');
    await tap(tester, 'ticket');
    expect(find.text('hug ui ticket.py'), findsOneWidget);
    await tap(tester, 'Back');
    await tap(tester, 'Documentation');
    expect(find.text('Help text'), findsOneWidget);
    await tap(tester, 'New project');
    expect(find.text('def greet(): pass'), findsOneWidget);
    expect(calls.last['action'], 'launcher');
    await tap(tester, 'Save starter');
    expect(calls[calls.length - 2], {
      'action': 'create_project',
      'review': 'opaque',
    });
    expect(find.textContaining('Saved hello_hug.py'), findsOneWidget);

    await tap(tester, 'Review greet');
    expect(calls.last, {
      'action': 'launcher',
      'module': 'hello_hug',
      'name': 'greet',
    });
    await tap(tester, 'Back');
    await tap(tester, 'Recently saved functions');
    await tap(tester, 'hello_hug.greet');
    expect(calls.last, {
      'action': 'launcher',
      'module': 'hello_hug',
      'name': 'greet',
    });
  });

  testWidgets('a narrow starter receipt stays visible as recents appear', (
    tester,
  ) async {
    await open(tester, 375);
    await tester.tap(find.byTooltip('Launcher'));
    await tester.pumpAndSettle();
    await tap(tester, 'New project');
    await tap(tester, 'Save starter');
    expect(find.text('Review greet').hitTestable(), findsOneWidget);
    expect(
      find.textContaining('Saved hello_hug.py').hitTestable(),
      findsOneWidget,
    );
  });

  testWidgets('search with Enter and recheck the preview before copying', (
    tester,
  ) async {
    await open(tester, 375);
    await tester.tap(find.byTooltip('Launcher'));
    await tester.pumpAndSettle();
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    final field = find.widgetWithText(TextField, 'Search current project');
    expect(tester.testTextInput.isVisible, isTrue);
    await tester.enterText(field, 'fare');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(calls.last, {'action': 'launcher', 'query': 'fare'});
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.text('fare(distance: int)'), findsOneWidget);
    final before = calls.length;
    await tap(tester, 'Example inputs');
    expect(find.text('{"distance":12}'), findsOneWidget);
    expect(calls, hasLength(before));
    await tap(tester, 'Example inputs');
    final copied = <String>[];
    final messenger = tester.binding.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') {
        copied.add(call.arguments['text']);
      }
      return null;
    });
    addTearDown(
      () => messenger.setMockMethodCallHandler(SystemChannels.platform, null),
    );
    final copy = find.byTooltip('Copy Desktop command');
    revision = 'two';
    await tester.ensureVisible(copy);
    await tester.tap(copy);
    await tester.pumpAndSettle();
    expect(find.textContaining('Source changed'), findsOneWidget);
    expect(copied, isEmpty);
    await tester.ensureVisible(copy);
    await tester.tap(copy);
    await tester.pumpAndSettle();
    expect(copied, ['hug ui ticket.py:fare']);
    missing = true;
    await tap(tester, 'Refresh');
    expect(find.text('Selection unavailable.'), findsOneWidget);
    expect(copy, findsNothing);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('fare'), findsOneWidget);
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
    expect(calls.map((c) => c['action']).toSet(), {
      'open',
      'describe',
      'launcher',
    });
  });
}
