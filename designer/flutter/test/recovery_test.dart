import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Recovery hides project actions and refresh checks files again', (
    tester,
  ) async {
    final requests = <String>[];
    Future<Data> call(Data action) async {
      requests.add(action['op']);
      return {
        'ok': true,
        'result': <String, dynamic>{
          'recovery': requests.length == 1 ? ['a\u202E.tmp'] : [],
          'targets': <Data>[],
          'can_create': requests.length != 1,
        },
      };
    }

    await tester.pumpWidget(MaterialApp(home: Studio(request: call)));
    await tester.pumpAndSettle();
    expect(find.text('Review interrupted saves'), findsOneWidget);
    expect(find.textContaining(r'a\u202e.tmp'), findsOneWidget);
    expect(find.text('New function'), findsNothing);
    await tester.tap(find.bySemanticsLabel('Refresh from disk'));
    await tester.pumpAndSettle();
    expect(requests, ['project', 'rescan']);
    expect(find.text('New function'), findsOneWidget);
  });

  testWidgets('Closing deferred browse never requests a full scan', (
    tester,
  ) async {
    final ops = <String>[];
    Future<Data> call(Data message) async {
      ops.add(message['op']);
      return {
        'ok': true,
        'result': <String, dynamic>{
          'deferred': true,
          'module': '',
          'module_kind': 'project',
          'targets': <Data>[],
          'modules': [
            <String, dynamic>{'name': 'parcel', 'kind': 'package'},
          ],
        },
      };
    }

    await tester.pumpWidget(Studio(request: call));
    await tester.pumpAndSettle();
    expect(find.text('Browse source'), findsOneWidget);
    await tester.tap(find.byType(CloseButton));
    await tester.pumpAndSettle();
    expect(ops, ['project', 'project_tree']);
    expect(find.textContaining('Choose Project'), findsOneWidget);
    expect(find.text('Start with a Python function'), findsNothing);
  });
}
