import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/data_model.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Navigate linked and embedded values without resolving them', (
    t,
  ) async {
    await t.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: DataModel(
            collections: [],
            records: [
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
    await tap('Preview activity picker');
    expect(find.text('Sample title · example A'), findsOneWidget);
    await tap('Sample title · example B');
    expect(find.text('Simulated selection · example B'), findsOneWidget);
    await tap('activity → Activity');
    expect(find.text('Record · Activity'), findsOneWidget);
    await tap('Back to Event');
    expect(find.text('Simulated selection · example B'), findsNothing);
  });
}
