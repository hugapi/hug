import 'package:flutter/services.dart' show LogicalKeyboardKey;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/data_model.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Navigate linked and embedded values without resolving them', (
    t,
  ) async {
    final labels = <String>[];
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DataModel(
            onLabel: (record, field, label) =>
                labels.add('$record.$field: $label'),
            collections: const [],
            records: const [
              {
                'name': 'Event',
                'line': 10,
                'fields': [
                  {
                    'name': 'activity',
                    'kind': 'int',
                    'relation': 'reference',
                    'target': 'Activity',
                    'label': 'title',
                    'archived': 'archived',
                    'optional': true,
                  },
                  {
                    'name': 'copy',
                    'kind': 'record',
                    'relation': 'embedded',
                    'target': 'Activity',
                  },
                ],
              },
              {
                'name': 'Activity',
                'line': 3,
                'fields': [
                  {'name': 'title', 'kind': 'str'},
                  {'name': 'caption', 'kind': 'str'},
                ],
              },
            ],
          ),
        ),
      ),
    );
    Future<void> tap(String label) async {
      final item = find.text(label);
      await t.ensureVisible(item);
      await t.pumpAndSettle();
      await t.tap(item);
      await t.pumpAndSettle();
    }

    await tap('Data model');
    expect(find.text('Zero or one target per record'), findsOneWidget);
    expect(find.text('Embedded value'), findsOneWidget);
    await tap('Inspect activity impact');
    expect(find.textContaining('Activity.title'), findsOneWidget);
    expect(find.textContaining('Activity.archived'), findsOneWidget);
    expect(find.textContaining('No direct use detected'), findsNWidgets(2));
    await tap('Back to model');
    await tap('Inspect copy impact');
    expect(find.textContaining('a copy of Activity'), findsOneWidget);
    expect(find.textContaining('Renaming'), findsNothing);
    await tap('Back to model');
    expect(labels, isEmpty);
    await tap('Preview activity picker');
    expect(find.text('Sample title · example A'), findsOneWidget);
    await tap('Sample title · example B');
    expect(find.text('Simulated selection · example B'), findsOneWidget);
    await tap('activity → Activity');
    expect(find.text('Record · Activity'), findsOneWidget);
    await tap('Back to Event');
    expect(find.text('Simulated selection · example B'), findsNothing);
    await tap('Review caption as activity label');
    expect(labels, ['Event.activity: caption']);
  });
  const link = {
    'record': 'Event',
    'field': 'activity',
    'alias': 'ActivityID',
    'target': 'Activity',
    'label': 'title',
    'archived': 'archived',
    'uses': ['Note.activity'],
  };
  const other = {
    'record': 'Event',
    'field': 'person',
    'alias': 'PersonID',
    'target': 'Person',
    'label': 'name',
  };
  Future<void> open(
    WidgetTester t,
    ValueChanged<Map<String, dynamic>>? review, {
    List<Map<String, dynamic>> choices = const [link, other],
    String name = 'activity',
  }) async {
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DataModel(
            records: [
              {
                'name': 'Event',
                'line': 3,
                'fields': [
                  {'name': name, 'kind': 'int'},
                  {'name': 'person', 'kind': 'int'},
                  {'name': 'unavailable', 'kind': 'int'},
                ],
              },
              {
                'name': 'Activity',
                'line': 1,
                'fields': [
                  {'name': 'title', 'kind': 'str'},
                ],
              },
              {
                'name': 'Person',
                'line': 2,
                'fields': [
                  {'name': 'name', 'kind': 'str'},
                ],
              },
            ],
            collections: const [],
            links: choices,
            onLink: review,
          ),
        ),
      ),
    );
    await t.tap(find.text('Data model'));
    await t.pumpAndSettle();
  }

  testWidgets('Only a matching field can drop on a reference', (t) async {
    final reviewed = <Map<String, dynamic>>[];
    await open(t, reviewed.add);
    expect(find.text('Link unavailable'), findsNothing);
    expect(find.text('Use ActivityID'), findsOneWidget);
    expect(find.text('Also used by Note.activity'), findsOneWidget);
    expect(find.text('Archive flag archived'), findsOneWidget);
    final source = find.text('Link activity');
    final target = find.text('Activity · title');
    final unrelated = find.text('Person · name');
    await t.ensureVisible(unrelated);
    await t.pumpAndSettle();
    await t.drag(source, t.getCenter(unrelated) - t.getCenter(source));
    await t.pumpAndSettle();
    expect(reviewed, isEmpty);
    await t.drag(source, t.getCenter(target) - t.getCenter(source));
    await t.pumpAndSettle();
    expect(reviewed.single, same(link));
    expect(find.text('Record · Event'), findsNothing);
  });

  testWidgets(
    'Choose a reference with a keyboard, or cancel without changing a field',
    (t) async {
      final reviewed = <Map<String, dynamic>>[];
      await open(t, reviewed.add);
      final source = find.text('Link activity');
      expect(find.bySemanticsLabel('Link activity'), findsOneWidget);
      await t.tap(source);
      await t.pumpAndSettle();
      expect(find.text('Link Event.activity'), findsOneWidget);
      await t.tap(find.text('Cancel'));
      await t.pumpAndSettle();
      expect(reviewed, isEmpty);
      Focus.of(t.element(source)).requestFocus();
      await t.pumpAndSettle();
      for (int i = 0; i < 2; i++) {
        await t.sendKeyEvent(LogicalKeyboardKey.enter);
        await t.pumpAndSettle();
      }
      expect(reviewed.single, same(link));
      expect(find.text('Record · Event'), findsNothing);
    },
  );

  testWidgets(
    'No review destination or no offers leaves the diagram read-only',
    (t) async {
      await open(t, null);
      expect(find.text('Link activity'), findsNothing);
      await t.tap(find.text('Close'));
      await t.pumpAndSettle();
      await open(t, (_) => fail("no review"), choices: const []);
      expect(find.text('Link activity'), findsNothing);
    },
  );

  testWidgets('Tap the destination on a narrow screen with long public names', (
    t,
  ) async {
    t.view.physicalSize = const Size(320, 620);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    const name = 'primary_activity_for_the_evening_creative_workshop';
    final choice = {
      ...link,
      'field': name,
      'alias': 'EveningWorkshopActivityIdentifier',
      'label': 'title_for_display_in_the_evening_workshop',
    };
    final reviewed = <Map<String, dynamic>>[];
    await open(t, reviewed.add, choices: [choice], name: name);
    expect(find.text('Link $name'), findsOneWidget);
    final destination = find.text('Activity · ${choice['label']}');
    await t.ensureVisible(destination);
    await t.pumpAndSettle();
    await t.tap(destination);
    await t.pumpAndSettle();
    expect(reviewed.single, same(choice));
    expect(t.takeException(), isNull);
  });
}
