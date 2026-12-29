import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  final open = find.text('Open inputs in Objects');
  final warning = find.textContaining('This iterator preview cannot continue');
  late List<Data> requests;

  Future<void> preview(
    WidgetTester tester, {
    bool workspace = true,
    bool iterator = true,
  }) async {
    requests = [];
    final form = <String, dynamic>{
      'name': 'count',
      'kind': 'class',
      'signature': '(start=0, step=1)',
      'parameters': [
        for (final name in ['start', 'step'])
          {
            'name': name,
            'kind': 'POSITIONAL_OR_KEYWORD',
            'control': 'integer',
            'required': false,
          },
      ],
    };
    await tester.pumpWidget(
      Application(
        request: (message) async {
          requests.add(message);
          return switch (message['action']) {
            'open' => {
              'explorer': <String, dynamic>{
                'workspace': workspace,
                'module': 'itertools',
                'symbol': 'count',
                'modules': [
                  {'name': 'itertools', 'kind': 'module'},
                ],
                'reviewed': {
                  'itertools': ['count'],
                },
              },
            },
            'describe' => {
              'name': 'itertools',
              'symbols': [form],
            },
            'run' => {
              'result': List.generate(50, (i) => 7 + 3 * i),
              'truncated': true,
              if (iterator) 'iterator_preview': true,
            },
            'workspace' => {
              'ok': true,
              'objects': [],
              'description': {...form, 'revision': 'r1'},
            },
            _ => throw StateError('Unexpected request'),
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'start'), '7');
    await tester.enterText(find.widgetWithText(TextField, 'step'), '3');
    await tester.ensureVisible(find.text('Run'));
    await tester.tap(find.text('Run'));
    await tester.pumpAndSettle();
    expect(requests.last['values'], {'start': '7', 'step': '3'});
  }

  testWidgets('count preview opens one fresh draft without executing it', (
    tester,
  ) async {
    await preview(tester);
    expect(warning, findsOneWidget);
    expect(find.textContaining('Run calls'), findsOneWidget);
    expect(
      find.textContaining('Review and approve a fresh call'),
      findsOneWidget,
    );
    expect(open, findsOneWidget);
    expect(
      tester.getBottomLeft(warning).dy,
      lessThan(tester.getTopLeft(open).dy),
    );
    expect(
      tester.getBottomLeft(open).dy,
      lessThan(tester.getTopLeft(find.textContaining('Inspect result ·')).dy),
    );
    await tester.ensureVisible(open);
    await tester.tap(open);
    await tester.pumpAndSettle();
    expect(requests.map((r) => r['action']), [
      'open',
      'describe',
      'run',
      'workspace',
    ]);
    expect(requests.last['request'], {
      'op': 'describe',
      'module': 'itertools',
      'name': 'count',
    });
    for (final (name, value) in [('start', '7'), ('step', '3')]) {
      final field = tester.widget<TextField>(
        find.widgetWithText(TextField, name),
      );
      expect(field.controller!.text, value);
    }
  });

  testWidgets('iterator warning does not enable Objects', (tester) async {
    await preview(tester, workspace: false);
    expect(warning, findsOneWidget);
    expect(open, findsNothing);
    expect(find.textContaining('fresh call'), findsNothing);
  });

  testWidgets('ordinary truncation keeps the original action', (tester) async {
    await preview(tester, iterator: false);
    expect(warning, findsNothing);
    expect(open, findsOneWidget);
    expect(
      tester.getTopLeft(open).dy,
      greaterThan(
        tester.getBottomLeft(find.textContaining('Inspect result ·')).dy,
      ),
    );
  });
}
