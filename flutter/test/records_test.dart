import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const writer = {
  'kind': 'form',
  'id': 'add',
  'title': 'Add a delivery',
  'button': 'Save',
  'fields': [
    {'name': 'note', 'kind': 'str', 'label': 'Note'},
  ],
};
const history = {
  'kind': 'table',
  'automatic': true,
  'id': 'history',
  'columns': ['Parcel', 'Destination'],
  'title': 'Deliveries',
  'refresh': 'update add',
};

Future<void> press(WidgetTester tester, String title) async {
  final target = find.text(title);
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  for (final automatic in [false, true]) {
    testWidgets('empty page with a continuation (automatic $automatic)', (
      tester,
    ) async {
      final pages = <String?>[];
      await tester.pumpWidget(
        Application(
          request: (message) async {
            if (message['action'] == 'open') {
              return {
                'root': {
                  ...history,
                  'automatic': automatic,
                  'presentation': {
                    'shared': {'kind': 'table', 'search': true},
                  },
                },
              };
            }
            expect(message['action'], 'read');
            pages.add(message['page']);
            if (message['page'] == null) return {'rows': [], 'next': 'older'};
            return {
              'rows': [
                ['Parcel A', 'Oak'],
              ],
            };
          },
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('No entries on this page.'), findsOneWidget);
      expect(find.text('No entries yet.'), findsNothing);
      await press(tester, 'Older');
      expect(find.text('Parcel A'), findsOneWidget);
      expect(pages, [null, 'older']);
    });
  }

  testWidgets('page search resets on immediate Older and Newest, not Refresh', (
    tester,
  ) async {
    final pages = <String?>[];
    await tester.pumpWidget(
      Application(
        request: (message) async {
          if (message['action'] == 'open') {
            return {
              'root': {
                ...history,
                'field_names': ['parcel', 'destination'],
                'presentation': {
                  'shared': {'kind': 'table', 'search': true},
                },
              },
            };
          }
          expect(message['action'], 'read');
          pages.add(message['page']);
          return {
            'rows': [
              [message['page'] == null ? 'Current' : 'Previous', 'Oak'],
            ],
            if (message['page'] == null) 'next': 'cursor',
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    final field = find.byType(TextField);
    String query() => tester.widget<TextField>(field).controller!.text;
    await tester.enterText(field, 'Current');
    await press(tester, 'Older');
    expect(query(), isEmpty);
    expect(find.text('Previous'), findsOneWidget);
    await tester.enterText(field, 'Previous');
    await press(tester, 'Refresh');
    expect(query(), 'Previous');
    await press(tester, 'Newest');
    expect(query(), isEmpty);
    expect(find.text('Current'), findsOneWidget);
    expect(pages, [null, 'cursor', 'cursor', null]);
  });

  testWidgets('generated history returns to newest after a linked write only', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(1040, 1000));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var writes = 0;
    final pages = <String?>[];
    var failRead = false;
    await tester.pumpWidget(
      Application(
        request: (message) async {
          if (message['action'] == 'open') {
            return {
              'root': {
                'kind': 'grid',
                'children': [writer, history],
              },
            };
          }
          if (message['action'] == 'submit') {
            writes++;
            if (writes == 1) return {'error': 'Check delivery'};
            return {'result': 'Saved'};
          }
          pages.add(message['page']);
          if (failRead) throw StateError('private');
          return {
            'rows': [
              [message['page'] == null ? 'New' : 'Previous', 'Oak'],
            ],
            if (message['page'] == null) 'next': 'cursor',
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(find.byType(Table), findsOneWidget);
    await press(tester, 'Older');
    await tester.enterText(find.byType(TextField), 'keep me');
    await tester.binding.setSurfaceSize(const Size(360, 800));
    await tester.pumpAndSettle();
    expect(find.byType(Table), findsNothing);
    expect(find.text('Previous'), findsOneWidget);
    await tester.binding.setSurfaceSize(const Size(1040, 1000));
    await tester.pumpAndSettle();
    expect(find.byType(Table), findsOneWidget);
    expect(find.text('keep me'), findsOneWidget);
    await press(tester, 'Refresh');
    await press(tester, 'Save');
    expect(find.text('Previous'), findsOneWidget);
    expect(pages, [null, 'cursor', 'cursor']);
    await press(tester, 'Save');
    expect(pages.last, isNull);
    expect(find.text('Newest'), findsNothing);
    expect(find.text('New'), findsOneWidget);
    expect(find.text('keep me'), findsOneWidget);
    failRead = true;
    await press(tester, 'Save');
    expect(find.textContaining('Could not read entries'), findsOneWidget);
    expect(find.text('Saved'), findsOneWidget);
    failRead = false;
    await press(tester, 'Refresh');
    expect(find.text('New'), findsOneWidget);
    expect(find.text('keep me'), findsOneWidget);
    expect(writes, 3);
  });

  testWidgets('manual result is inert until submission and retires on edit', (
    tester,
  ) async {
    var calls = 0;
    await tester.pumpWidget(
      Application(
        request: (message) async {
          if (message['action'] == 'open') return {'root': writer};
          expect(message['action'], 'submit');
          calls++;
          return {
            'result': '2 entries',
            'records': {
              'columns': ['Parcel', 'Destination'],
              'rows': [
                ['007', 'Portland'],
                ['008', 'Salem'],
              ],
            },
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(calls, 0);
    expect(find.byType(HugRecords), findsNothing);
    await tester.enterText(find.byType(TextField), 'query');
    await press(tester, 'Save');
    expect(find.text('2 entries'), findsOneWidget);
    expect(find.text('Parcel'), findsOneWidget);
    expect(find.text('007'), findsOneWidget);
    expect(find.bySemanticsLabel('Parcel, 007'), findsOneWidget);
    await tester.binding.setSurfaceSize(const Size(320, 720));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpAndSettle();
    expect(find.byType(Table), findsNothing);
    expect(find.text('Parcel'), findsNWidgets(2));
    expect(find.text('Salem'), findsOneWidget);
    expect(find.text('query'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'another');
    await tester.pumpAndSettle();
    expect(find.byType(HugRecords), findsNothing);
    expect(calls, 1);
  });

  testWidgets('wide records scroll with headers and keep distinct row colors', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: hugTheme(Brightness.dark),
        home: Scaffold(
          body: HugRecords(
            columns: List.generate(10, (i) => 'Column $i'),
            rows: List.generate(
              2,
              (n) => List.generate(10, (i) => 'Value $n-$i'),
            ),
          ),
        ),
      ),
    );
    final table = tester.widget<Table>(find.byType(Table));
    expect(table.children[1].decoration, isNot(table.children[2].decoration));
    final x = tester.getTopLeft(find.text('Column 9')).dx;
    await tester.dragFrom(const Offset(640, 64), const Offset(-580, 0));
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(find.text('Column 9')).dx, lessThan(x));
    expect(
      tester.getTopLeft(find.text('Column 9')).dx,
      tester.getTopLeft(find.text('Value 0-9')).dx,
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('sidebar searches reader labels and loads only on selection', (
    tester,
  ) async {
    var reads = 0;
    await tester.pumpWidget(
      Application(
        request: (msg) async {
          if (msg['action'] == 'open') {
            return {
              'root': {
                'kind': 'sidebar',
                'children': [writer, history],
              },
            };
          }
          reads++;
          return {'rows': []};
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).first, 'destination');
    await tester.pumpAndSettle();
    expect(reads, 0);
    await press(tester, 'Deliveries');
    expect(find.text('No entries yet.'), findsOneWidget);
    expect(reads, 1);
  });
}
