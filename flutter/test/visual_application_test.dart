import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

const records = {
  'kind': 'table',
  'id': 'activities',
  'title': 'Activities',
  'automatic': true,
  'columns': ['Activity', 'Added At', 'Author'],
  'field_names': ['name', 'added_at', 'author'],
  'presentation': {
    'wide': {
      'kind': 'table',
      'fields': ['added_at', 'name'],
    },
    'narrow': {
      'kind': 'cards',
      'fields': ['name', 'author'],
      'title': 'name',
      'subtitle': 'author',
    },
  },
  'refresh': 'create_activity',
};
const writer = {
  'kind': 'form',
  'id': 'create_activity',
  'title': 'Create activity',
  'button': 'Save',
  'fields': [
    {'name': 'activity.name', 'kind': 'str', 'label': 'Activity name'},
  ],
};

void main() {
  testWidgets('module blocks and mappings reflow without reads or writes', (
    tester,
  ) async {
    addTearDown(tester.view.reset);
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1000, 900);
    var reads = 0;
    var writes = 0;
    await tester.pumpWidget(
      Application(
        request: (message) async {
          switch (message['action']) {
            case 'open':
              return {
                'root': {
                  'kind': 'grid',
                  'children': [
                    {'kind': 'heading', 'text': 'Studio diary'},
                    {'kind': 'text', 'text': 'Pick one exercise.'},
                    {'kind': 'spacer'},
                    writer,
                    records,
                  ],
                },
              };
            case 'read':
              reads++;
              return {
                'rows': [
                  [writes == 0 ? 'Drawing' : 'Shading', '12:05', 'Kim'],
                ],
              };
            case 'submit':
              writes++;
              expect(message['values']['activity.name'], 'Shading');
              return {'result': 'Saved'};
            default:
              throw StateError('Unexpected call');
          }
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Studio diary'), findsOneWidget);
    expect(find.text('Pick one exercise.'), findsOneWidget);
    expect(find.text('Unsupported component.'), findsNothing);
    expect(find.byType(Table), findsOneWidget);
    expect(find.text('12:05'), findsOneWidget);
    expect(find.text('Kim'), findsNothing);
    expect(
      tester.getTopLeft(find.text('Create activity')).dx,
      lessThan(tester.getTopLeft(find.text('Activities')).dx),
    );
    await tester.enterText(find.byType(TextField), 'Shading');
    tester.view.physicalSize = const Size(375, 830);
    await tester.pumpAndSettle();
    expect(find.byType(Table), findsNothing);
    expect(find.text('Drawing'), findsOneWidget);
    expect(find.text('Kim'), findsOneWidget);
    expect(find.text('12:05'), findsNothing);
    expect(find.text('Shading'), findsOneWidget);
    expect(reads, 1);
    expect(writes, 0);
    await tester.ensureVisible(find.text('Save'));
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();
    expect(find.text('Drawing'), findsNothing);
    expect(find.text('Shading'), findsNWidgets(2));
    tester.view.physicalSize = const Size(1040, 900);
    await tester.pumpAndSettle();
    expect(find.byType(Table), findsOneWidget);
    expect(find.text('Shading'), findsNWidgets(2));
    expect(reads, 2);
    expect(writes, 1);
    expect(tester.takeException(), isNull);
  });
}
