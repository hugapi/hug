import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

Widget amounts(
  List<String> values, {
  Object decimals = const {'price': 2},
  String kind = 'table',
  Map<String, dynamic>? wide,
}) => MaterialApp(
  home: Scaffold(
    body: SingleChildScrollView(
      child: HugRecords(
        fieldNames: const ['omitted', 'price'],
        columns: const ['Omitted', 'Cost'],
        rows: [
          for (final value in values) ['hidden', value],
        ],
        presentation: {
          'shared': {
            'kind': kind,
            'fields': ['price'],
            'decimals': decimals,
          },
          'wide': ?wide,
        },
      ),
    ),
  ),
);

void main() {
  testWidgets('Round ties on decimal digits, keep zero and absence distinct', (
    t,
  ) async {
    await t.pumpWidget(
      amounts([
        '1.005',
        '-2.675',
        '9007199254740993',
        '2.5e-2',
        '1.23E+3',
        '-0.0',
        '0',
        '-0.001',
        '—',
      ]),
    );
    for (final value in [
      '1.01',
      '-2.68',
      '9007199254740993.00',
      '0.03',
      '1230.00',
      '—',
    ]) {
      expect(find.text(value), findsOneWidget);
    }
    expect(find.text('0.00'), findsNWidgets(3));
    expect(find.bySemanticsLabel(RegExp('Cost, 1.01')), findsOneWidget);
    expect(find.bySemanticsLabel(RegExp('hidden|1\\.005')), findsNothing);
    await t.pumpWidget(
      amounts(['-9.5', '9.499'], decimals: const {'price': 0}),
    );
    expect(find.text('-10'), findsOneWidget);
    expect(find.text('9'), findsOneWidget);
  });

  testWidgets(
    'Only row views inherit decimal formats, including an explicit reset',
    (t) async {
      for (final kind in ['table', 'auto', 'list', 'cards', 'grid']) {
        await t.pumpWidget(amounts(['5'], wide: {'kind': kind}));
        expect(find.text('5.00'), findsOneWidget);
      }
      await t.pumpWidget(
        amounts(['5'], wide: {'kind': 'cards', 'decimals': <String, int>{}}),
      );
      expect(find.text('5'), findsOneWidget);
      await t.pumpWidget(
        amounts(
          ['1.005', '2.005'],
          wide: {'kind': 'summary', 'metric': 'price'},
        ),
      );
      expect(find.text('Cost total · 3.01'), findsOneWidget);
      await t.pumpWidget(
        amounts(['1.005'], wide: {'kind': 'chart', 'metric': 'price'}),
      );
      expect(find.text('Record 1 · 1.005'), findsOneWidget);
      await t.pumpWidget(
        amounts(['1.005'], wide: {'kind': 'selection', 'title': 'price'}),
      );
      await t.tap(find.byType(DropdownButton<int>));
      await t.pumpAndSettle();
      expect(find.text('1 · 1.005'), findsWidgets);
    },
  );

  testWidgets('Invalid maps cannot project omitted fields or guess numbers', (
    t,
  ) async {
    for (final rule in [
      {'omitted': 2},
      {'price': 7},
      {'price': -1},
      {'price': '2'},
      false,
      {'price': 2},
    ]) {
      await t.pumpWidget(amounts(['text'], decimals: rule));
      expect(
        find.text('Check the result view and its fields in studio.'),
        findsOneWidget,
      );
      expect(find.text('hidden'), findsNothing);
    }
  });

  testWidgets(
    'Filtering collisions and resizing use the loaded page without another read',
    (t) async {
      final actions = <String>[];
      final values = [
        ['Oak', '2.504'],
        ['Ash', '2.502'],
      ];
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.reset);
      Future<void> resize(double width) async {
        t.view.physicalSize = Size(width, 800);
        await t.pumpAndSettle();
      }

      await resize(390);
      await t.pumpWidget(
        Application(
          request: (message) async {
            actions.add(message['action']);
            if (message['action'] == 'open') {
              return {
                'root': {
                  'id': 'inventory',
                  'kind': 'table',
                  'automatic': true,
                  'title': 'Parts',
                  'columns': ['Part', 'Cost'],
                  'field_names': ['name', 'price'],
                  'presentation': {
                    'shared': {
                      'kind': 'auto',
                      'search': true,
                      'decimals': {'price': 2},
                    },
                    'wide': {
                      'kind': 'table',
                      'decimals': {'price': 3},
                    },
                  },
                },
              };
            }
            return {'rows': values};
          },
        ),
      );
      await t.pumpAndSettle();
      final search = find.byType(TextField);
      expect(find.text('2.50'), findsNWidgets(2));
      await t.enterText(search, '2.504');
      await t.pumpAndSettle();
      expect(find.text('No matches on this page.'), findsOneWidget);
      await resize(1040);
      expect(find.text('Oak'), findsOneWidget);
      expect(find.text('Ash'), findsNothing);
      expect(find.bySemanticsLabel(RegExp('Cost, 2[.]504')), findsOneWidget);
      await resize(390);
      expect(find.text('No matches on this page.'), findsOneWidget);
      await t.enterText(search, '2.50');
      await t.pumpAndSettle();
      expect(find.text('Oak'), findsOneWidget);
      expect(find.text('Ash'), findsOneWidget);
      expect(actions, ['open', 'read']);
      expect(values, [
        ['Oak', '2.504'],
        ['Ash', '2.502'],
      ]);
    },
  );
}
