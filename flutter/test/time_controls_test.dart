import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

Widget host(Widget body) => MaterialApp(
  theme: hugTheme(Brightness.light),
  home: Scaffold(
    body: SingleChildScrollView(
      child: Padding(padding: const EdgeInsets.all(12), child: body),
    ),
  ),
);

void main() {
  testWidgets('Set Finished keeps its draft without submitting it when off', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    const stamp = '2026-11-01T01:15:04.250';
    const readback = '2026-11-01 01:15:04.250';
    await tester.binding.setSurfaceSize(const Size(320, 960));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      host(
        MediaQuery(
          data: const MediaQueryData(textScaler: TextScaler.linear(1.4)),
          child: HugForm(
            form: const {
              'id': 'appointment',
              'title': 'Workshop',
              'button': 'Save',
              'fields': [
                {
                  'name': 'finished',
                  'label': 'Finished',
                  'kind': 'datetime',
                  'nullable': true,
                  'default': null,
                },
              ],
            },
            submit: (values) async {
              sent.add(values);
              return {'result': 'Saved'};
            },
          ),
        ),
      ),
    );
    Future<void> toggle() async {
      await tester.tap(find.text('Set Finished'));
      await tester.pumpAndSettle();
    }

    expect(find.byType(TextField), findsNothing);
    await toggle();
    await tester.enterText(find.byType(TextField), stamp);
    await tester.pumpAndSettle();
    expect(find.text(readback), findsOneWidget);
    await tester.binding.setSurfaceSize(const Size(1200, 960));
    await tester.pumpAndSettle();
    expect(find.text(readback), findsNothing);
    await toggle();
    await toggle();
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      stamp,
    );
    await toggle();
    expect(sent, isEmpty);
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(sent.single, containsPair('finished', null));
  });

  testWidgets('Today and Now set local drafts explicitly and never submit', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    await tester.binding.setSurfaceSize(const Size(320, 960));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    Widget form(bool inert) => host(
      HugForm(
        inert: inert,
        form: const {
          'id': 'session',
          'title': 'Workshop',
          'button': 'Save',
          'fields': [
            {'name': 'day', 'kind': 'date', 'label': 'Day'},
            {
              'name': 'start',
              'kind': 'time',
              'label': 'Start',
              'nullable': true,
              'default': null,
            },
            {'name': 'end', 'kind': 'datetime', 'label': 'End'},
          ],
        },
        submit: (values) async {
          sent.add(values);
          return {'result': 'Saved'};
        },
      ),
    );
    await tester.pumpWidget(form(true));
    expect(
      tester
          .widgetList<TextButton>(find.byType(TextButton))
          .every((b) => b.onPressed == null),
      isTrue,
    );
    await tester.pumpWidget(form(false));
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel(RegExp('Use now for Start')), findsNothing);
    await tester.tap(find.text('Set Start'));
    await tester.pumpAndSettle();
    final before = DateTime.now();
    await tester.tap(find.text('Today'));
    await tester.pumpAndSettle();
    await tester.tap(find.bySemanticsLabel(RegExp('Use now for Start')));
    await tester.pumpAndSettle();
    await tester.tap(find.bySemanticsLabel(RegExp('Use now for End')));
    await tester.pumpAndSettle();
    final after = DateTime.now();
    expect(sent, isEmpty);
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    final values = sent.single;
    expect(
      values['day'],
      anyOf(
        [
          before,
          after,
        ].map((t) => t.toIso8601String().substring(0, 10)).toList(),
      ),
    );
    expect(values['start'], matches(RegExp(r'^\d\d:\d\d:\d\d$')));
    expect(values['end'], matches(RegExp(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$')));
    final local = DateTime.parse(values['end']);
    expect(local.isUtc, isFalse);
    expect(local.isAfter(before.subtract(const Duration(seconds: 1))), isTrue);
    expect(local.isAfter(after), isFalse);
  });

  testWidgets(
    'Timeline groups consecutive source dates without changing offsets or order',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 980));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        host(
          const HugRecords(
            columns: ['Activity', 'Start', 'Notes'],
            fieldNames: ['name', 'started', 'notes'],
            rows: [
              ['Open', '2028-02-29 00:05:30+12:00', 'One'],
              ['Close', '2028-02-29T01:05:30+12:00', 'Two'],
              ['Next', '2028-03-01', 'Three'],
              ['Later', '—', 'Four'],
              ['Earlier', '2028-02-29', 'Five'],
            ],
            presentation: {
              'shared': {
                'kind': 'timeline',
                'time': 'started',
                'title': 'name',
                'fields': ['started', 'name'],
              },
            },
          ),
        ),
      );
      expect(find.text('2028-02-29'), findsNWidgets(2));
      expect(find.text('2028-03-01'), findsOneWidget);
      expect(find.text('Undated'), findsOneWidget);
      expect(find.text('One'), findsNothing);
      expect(find.text('00:05:30+12:00'), findsOneWidget);
      expect(
        find.bySemanticsLabel('Start, 2028-02-29T01:05:30+12:00'),
        findsOneWidget,
      );
      expect(
        tester.getTopLeft(find.text('Open')).dy,
        lessThan(tester.getTopLeft(find.text('Close')).dy),
      );
      expect(
        tester.getTopLeft(find.text('Later')).dy,
        lessThan(tester.getTopLeft(find.text('Earlier')).dy),
      );
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Timeline refuses unavailable time and remains clear for an empty page',
    (tester) async {
      Future<void> show(String time, List<List<String>> rows) =>
          tester.pumpWidget(
            host(
              HugRecords(
                columns: const ['When', 'Text'],
                rows: rows,
                presentation: {
                  'shared': {'kind': 'timeline', 'time': time},
                },
              ),
            ),
          );
      await show('When', []);
      expect(find.text('No entries yet.'), findsOneWidget);
      await show('Missing', [
        ['2026-12-27', 'Not displayed'],
      ]);
      expect(find.textContaining('Check the result view'), findsOneWidget);
      expect(find.text('Not displayed'), findsNothing);
      await show('When', [
        ['unusable', 'Not displayed'],
      ]);
      expect(find.textContaining('Choose a date'), findsOneWidget);
      expect(find.text('Not displayed'), findsNothing);
    },
  );
}
