import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/tool_browser.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Submit only a unique search; clearing keeps focus and drafts', (
    t,
  ) async {
    final seen = <int>[];
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: HugToolChooser(
            tools: const [
              {'title': 'New activity', 'id': 'new'},
              {'title': 'Activity history', 'id': 'recent'},
            ],
            selected: 0,
            onSelect: seen.add,
          ),
        ),
      ),
    );
    final field = find.byType(TextField);
    for (final text in [' ', 'activity', 'missing', ' History ']) {
      await t.enterText(field, text);
      await t.pumpAndSettle();
      expect(seen, isEmpty);
      await t.testTextInput.receiveAction(TextInputAction.search);
      await t.pumpAndSettle();
    }
    expect(seen, [1]);
    await t.tap(find.bySemanticsLabel('Clear tool search'));
    await t.pumpAndSettle();
    expect(t.widget<TextField>(field).focusNode!.hasFocus, isTrue);
    await t.enterText(field, 'missing');
    await t.pumpAndSettle();
    await t.sendKeyEvent(LogicalKeyboardKey.escape);
    await t.pumpAndSettle();
    expect(t.widget<TextField>(field).controller!.text, isEmpty);
    expect(find.byType(ListTile), findsNWidgets(2));
    expect(seen, [1]);
  });
  testWidgets(
    'Chooser keeps a local query and reindexes changed group labels without selecting',
    (t) async {
      final seen = <int>[];
      Future<void> render(String group) => t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HugToolChooser(
              tools: [
                {'title': 'Add', 'id': 'create', 'group': group},
                {'title': 'Report', 'id': 'recent'},
              ],
              selected: 1,
              onSelect: seen.add,
            ),
          ),
        ),
      );
      await render('Workshop');
      await t.enterText(find.byType(TextField), 'workshop');
      await t.pumpAndSettle();
      expect(find.text('Add'), findsOneWidget);
      expect(find.text('Report'), findsNothing);
      await render('Archive');
      expect(find.text('No matching tools'), findsOneWidget);
      expect(seen, isEmpty);
      await t.enterText(find.byType(TextField), 'rep');
      await t.pumpAndSettle();
      await t.tap(find.text('Report'));
      expect(seen, [1]);
    },
  );
  testWidgets('Grouped destinations match later captions but never data', (
    t,
  ) async {
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: HugToolChooser(
            selected: 0,
            onSelect: (_) => fail('search selected a page'),
            tools: [
              {
                'id': 'guest',
                'title': 'Desk',
                'children': [
                  {
                    'kind': 'column',
                    'children': [
                      {
                        'kind': 'tool',
                        'control': {
                          'fields': [
                            {'label': 'Visitor'},
                          ],
                        },
                      },
                      {
                        'kind': 'tool',
                        'control': {
                          'group': 'Warehouse',
                          'fields': [
                            {'label': 'Material', 'default': 'Oak'},
                          ],
                        },
                      },
                      {
                        'kind': 'tool',
                        'control': {
                          'columns': ['Recorded at'],
                          'rows': [
                            ['Yesterday'],
                          ],
                        },
                      },
                    ],
                  },
                ],
              },
            ],
          ),
        ),
      ),
    );
    for (final q in [
      'Warehouse',
      'Material',
      'Recorded at',
      'Oak',
      'Yesterday',
    ]) {
      await t.enterText(find.byType(TextField), q);
      await t.pumpAndSettle();
      expect(
        find.text('Desk'),
        ['Oak', 'Yesterday'].contains(q) ? findsNothing : findsOneWidget,
        reason: q,
      );
    }
  });
  testWidgets(
    'A resize reindexes resolved captions without activating destinations',
    (t) async {
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.resetDevicePixelRatio);
      addTearDown(t.view.resetPhysicalSize);
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HugToolChooser(
              selected: 0,
              onSelect: (_) => fail('unexpected launch'),
              tools: [
                {
                  'id': 'stock',
                  'title': 'Shelf',
                  'fields': [
                    {'label': 'Material'},
                  ],
                  'children': [
                    {
                      'kind': 'tool',
                      'control': {
                        'fields': [
                          {'name': 'item', 'label': 'Material'},
                        ],
                      },
                      'inputs': {
                        'item': {
                          'narrow': {'label': 'Stock code'},
                        },
                      },
                    },
                    {
                      'kind': 'tool',
                      'control': {
                        'columns': ['Author', 'Recorded At'],
                        'field_names': ['author', 'recorded_at'],
                        'presentation': {
                          'shared': {
                            'fields': ['author'],
                          },
                          'narrow': {
                            'fields': ['recorded_at'],
                          },
                        },
                      },
                    },
                  ],
                },
              ],
            ),
          ),
        ),
      );
      for (final q in ['Material', 'Stock code', 'Recorded At', 'Author']) {
        await t.enterText(find.byType(TextField), q);
        for (final width in [900.0, 390.0, 900.0]) {
          t.view.physicalSize = Size(width, 740);
          await t.pumpAndSettle();
          final shown =
              (width < 600) == ['Stock code', 'Recorded At'].contains(q);
          expect(
            find.text('Shelf'),
            shown ? findsOneWidget : findsNothing,
            reason: '$q at $width',
          );
          expect(find.text(q), findsOneWidget);
        }
      }
    },
  );
  testWidgets('filters lazily, retains drafts and selection through reflow', (
    tester,
  ) async {
    final tools = List.generate(
      1000,
      (i) => <String, dynamic>{
        'id': 'tool_$i',
        'title': 'Task $i',
        'description': 'operation $i',
        'group': i == 999 ? 'Shipping' : 'Workshop',
        'fields': [
          {'label': 'Field $i'},
        ],
      },
    );
    final built = <String>{};
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ToolBrowser(
            tools: tools,
            render: (tool, width) {
              built.add(tool['id']);
              return TextField(key: ValueKey<String>(tool['id']));
            },
          ),
        ),
      ),
    );
    expect(built, {'tool_0'});
    await tester.enterText(find.byKey(const ValueKey('tool_0')), '007');
    await tester.enterText(find.byType(TextField).first, 'shipping');
    await tester.pumpAndSettle();
    await tester.tap(find.text('Task 999'));
    await tester.pumpAndSettle();
    expect(built, {'tool_0', 'tool_999'});
    await tester.enterText(find.byKey(const ValueKey('tool_999')), 'draft');
    await tester.binding.setSurfaceSize(const Size(375, 740));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpAndSettle();
    expect(find.text('draft'), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, 'Field 0');
    await tester.pumpAndSettle();
    await tester.tap(find.text('Task 0'));
    await tester.pumpAndSettle();
    expect(find.text('007'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
