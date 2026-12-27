import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

Widget host(
  String kind, {
  bool inert = false,
  bool search = true,
  List<String> fields = const ['name', 'hours', 'day'],
}) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      child: HugRecords(
        columns: const ['Name', 'Hours', 'Day', 'Omitted'],
        fieldNames: const ['name', 'hours', 'day', 'omitted'],
        rows: const [
          ['Pack', '1', '2026-02-01', 'hidden'],
          ['Sort', '3', '2026-02-02', 'hidden'],
        ],
        inert: inert,
        searchTitle: 'Tasks',
        presentation: {
          'shared': {
            'kind': kind,
            'search': search,
            'fields': fields,
            'title': 'name',
            if (kind == 'chart') 'metric': 'hours',
            if (['timeline', 'calendar'].contains(kind)) 'time': 'day',
            if (kind == 'custom') 'companion': 'table',
          },
        },
      ),
    ),
  ),
);

void main() {
  for (final kind in [
    'auto',
    'table',
    'cards',
    'grid',
    'list',
    'timeline',
    'calendar',
    'chart',
    'selection',
    'custom',
    'json',
  ]) {
    testWidgets('Search projected $kind values only', (t) async {
      await t.pumpWidget(host(kind));
      final input = find.byType(TextField);
      await t.enterText(input, 'hidden');
      await t.pump();
      expect(find.text('No matches on this page.'), findsOneWidget);
      if (kind == 'chart') {
        await t.enterText(input, '2026');
        await t.pump();
        expect(find.text('No matches on this page.'), findsOneWidget);
      }
      await t.enterText(input, '  sOr ');
      await t.pumpAndSettle();
      expect(find.text('1 of 2 on this page'), findsOneWidget);
      expect(find.textContaining('Pack'), findsNothing);
      expect(find.bySemanticsLabel('Clear search'), findsOneWidget);
      await t.tap(find.bySemanticsLabel('Clear search'));
      await t.pumpAndSettle();
      expect(t.widget<TextField>(input).controller!.text, isEmpty);
      expect(find.text('1 of 2 on this page'), findsNothing);
    });
  }
  testWidgets('Opt in, preview, aggregate and change of projection', (t) async {
    final input = find.byType(TextField);
    await t.pumpWidget(host('summary'));
    expect(input, findsNothing);
    await t.pumpWidget(host('table', search: false));
    expect(input, findsNothing);
    await t.pumpWidget(host('table', inert: true));
    expect(t.widget<TextField>(input).enabled, isFalse);
    await t.pumpWidget(host('table'));
    await t.enterText(input, '2026');
    await t.pumpWidget(host('table', fields: ['name']));
    expect(t.widget<TextField>(input).controller!.text, isEmpty);
  });
}
