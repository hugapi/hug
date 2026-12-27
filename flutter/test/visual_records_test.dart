import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const columns = ['Title', 'Added by', 'Added at'];
const names = ['title', 'author', 'added_at'];
const rows = [
  ['Sketch', 'Lee', '12:05'],
  ['Read', 'Bo', '13:15'],
];

Widget host(Widget child, {double width = 600, double cellWidth = 300}) {
  return MaterialApp(
    theme: hugTheme(Brightness.dark),
    home: Scaffold(
      body: MediaQuery(
        data: MediaQueryData(size: Size(width, 640)),
        child: SingleChildScrollView(
          child: SizedBox(width: cellWidth, child: child),
        ),
      ),
    ),
  );
}

void main() {
  testWidgets(
    'Inert fieldBuilder selects an entire field without enabling input',
    (tester) async {
      var calls = 0;
      final selected = <String>[];
      Widget form(bool inert) => host(
        HugForm(
          inert: inert,
          form: const {
            'id': 'capture',
            'title': 'New entry',
            'fields': [
              {
                'name': 'activity.title',
                'kind': 'str',
                'label': 'Name',
                'nullable': true,
              },
            ],
          },
          submit: (_) async {
            calls++;
            return {'result': 'Saved'};
          },
          fieldBuilder: (name, input) => GestureDetector(
            onTap: () => selected.add(name),
            behavior: HitTestBehavior.opaque,
            child: IgnorePointer(child: input),
          ),
        ),
      );
      await tester.pumpWidget(form(true));
      await tester.tapAt(tester.getCenter(find.text('Use null for Name')));
      await tester.tap(find.byType(FilledButton));
      await tester.pumpAndSettle();
      expect(selected, ['activity.title']);
      expect(calls, 0);
      await tester.pumpWidget(form(false));
      await tester.tap(find.text('Use null for Name'));
      await tester.tap(find.byType(FilledButton));
      await tester.pumpAndSettle();
      expect(selected, ['activity.title']);
      expect(calls, 1);
    },
  );

  testWidgets(
    'Viewport overrides inherit order independent of grid cell width',
    (tester) async {
      const records = HugRecords(
        fieldNames: names,
        columns: columns,
        rows: rows,
        presentation: {
          'shared': {
            'kind': 'table',
            'fields': ['author', 'title'],
          },
          'narrow': {'kind': 'cards', 'title': 'title', 'subtitle': 'author'},
        },
      );
      await tester.pumpWidget(host(records, width: 600, cellWidth: 250));
      expect(find.byType(Table), findsOneWidget);
      expect(
        tester.getTopLeft(find.text('Lee')).dx,
        lessThan(tester.getTopLeft(find.text('Sketch')).dx),
      );
      expect(find.text('12:05'), findsNothing);
      await tester.pumpWidget(host(records, width: 599, cellWidth: 580));
      expect(find.byType(Table), findsNothing);
      expect(
        tester.getTopLeft(find.text('Sketch')).dy,
        lessThan(tester.getTopLeft(find.text('Lee')).dy),
      );
      expect(find.bySemanticsLabel('Added by, Lee'), findsOneWidget);
      expect(find.bySemanticsLabel('Title, Sketch'), findsOneWidget);
      expect(find.text('Added at'), findsNothing);
      expect(find.text('12:05'), findsNothing);
    },
  );

  testWidgets('List, grid and auto adapt without duplicating a mapped value', (
    tester,
  ) async {
    Future<void> view(String kind) => tester.pumpWidget(
      host(
        HugRecords(
          fieldNames: names,
          columns: columns,
          rows: rows,
          presentation: {
            'shared': {'kind': 'cards', 'title': 'title'},
            'wide': {'kind': kind},
          },
        ),
        cellWidth: 620,
      ),
    );
    await view('grid');
    expect(
      tester.getTopLeft(find.text('Read')).dy,
      tester.getTopLeft(find.text('Sketch')).dy,
    );
    expect(
      tester.getTopLeft(find.text('Read')).dx,
      greaterThan(tester.getTopLeft(find.text('Sketch')).dx),
    );
    await view('list');
    expect(find.byType(Divider), findsOneWidget);
    expect(
      tester.getTopLeft(find.text('Read')).dy,
      greaterThan(tester.getTopLeft(find.text('Sketch')).dy),
    );
    await view('auto');
    expect(find.byType(Table), findsOneWidget);
    expect(find.text('Read'), findsOneWidget);
  });

  testWidgets('Stale mappings never reveal a fallback set of columns', (
    tester,
  ) async {
    for (final mapping in [
      {'kind': 'unknown'},
      {
        'fields': ['other'],
      },
      {
        'fields': ['author', 'author'],
      },
      {
        'fields': ['title'],
        'subtitle': 'author',
      },
      {'title': 'other'},
      {'title': 'title', 'subtitle': 'title'},
    ]) {
      await tester.pumpWidget(
        host(
          HugRecords(
            fieldNames: names,
            columns: columns,
            rows: rows,
            presentation: {'shared': mapping},
          ),
        ),
      );
      expect(find.textContaining('Check the result view'), findsOneWidget);
      expect(find.text('Sketch'), findsNothing);
      expect(find.text('Lee'), findsNothing);
    }
    await tester.pumpWidget(
      host(
        const HugRecords(
          columns: columns,
          rows: [
            ['Lee'],
          ],
        ),
      ),
    );
    expect(find.text('Cannot display these entries.'), findsOneWidget);
    expect(find.text('Lee'), findsNothing);
  });

  testWidgets(
    'Manual result uses the form mapping only on explicit submission',
    (tester) async {
      var calls = 0;
      await tester.pumpWidget(
        host(
          HugForm(
            form: const {
              'id': 'lookup',
              'title': 'Find',
              'fields': [],
              'presentation': {
                'shared': {
                  'kind': 'table',
                  'fields': ['added_at'],
                },
              },
              'field_names': names,
            },
            submit: (values) async {
              calls++;
              return {
                'result': 'Two matches',
                'records': {'columns': columns, 'rows': rows},
              };
            },
          ),
        ),
      );
      expect(calls, 0);
      await tester.tap(find.byType(FilledButton));
      await tester.pumpAndSettle();
      expect(calls, 1);
      expect(find.text('12:05'), findsOneWidget);
      expect(find.text('Lee'), findsNothing);
    },
  );
}
