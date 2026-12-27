import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

import 'table_filters_test.dart' show table, writer, initial;

void main() {
  testWidgets('each shared view opts in to reading its applied page only', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(360, 844);
    addTearDown(t.view.reset);
    final requestLog = <Data>[];
    var allowed = true;

    Future<Data> request(Data message) async {
      requestLog.add(message);
      switch (message['action']) {
        case 'open':
          return {'sign_in': '/'};
        case 'sign_in':
          return {
            'can_sign_out': true,
            'access': 'Kim',
            'root': {
              'kind': 'column',
              'children': [
                writer,
                table,
                {...table, 'id': 'right', 'title': 'Right'},
                {...table, 'id': 'live', 'title': 'Polling', 'every': 60},
              ],
            },
          };
        case 'read':
          if (!allowed) return {'denied': true};
          return {
            'rows': [
              [message['id'] + ' visible'],
            ],
            'next': 'older-page',
          };
        default:
          throw StateError('Unexpected action');
      }
    }

    Future<void> press(Finder control) async {
      await t.ensureVisible(control);
      await t.pumpAndSettle();
      await t.tap(control);
      await t.pumpAndSettle();
    }

    Future<void> resume() async {
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await t.pumpAndSettle();
    }

    await t.pumpWidget(Application(request: request));
    await t.pumpAndSettle();
    await t.enterText(find.byType(TextField), 'temporary');
    await press(find.text('Sign in'));
    expect(find.text('Refresh on return'), findsNWidgets(2));
    expect(requestLog.length, 5);
    await resume();
    expect(requestLog.length, 5);
    await t.enterText(find.byType(TextField), 'unfinished');
    await press(find.text('Older').first);
    await press(find.text('All').first);
    await press(find.text('News').last);
    final toggle = find.text('Refresh on return').first;
    await press(toggle);
    expect(requestLog.length, 6);
    await resume();
    expect(requestLog.length, 7);
    expect(requestLog.last, {
      'action': 'read',
      'access': 'Kim',
      'id': 'left',
      'page': 'older-page',
      'filters': initial,
    });
    expect(find.text('unfinished'), findsOneWidget);
    expect(find.text('News'), findsOneWidget);
    await press(toggle);
    await resume();
    expect(requestLog.length, 7);
    await press(toggle);
    allowed = false;
    await resume();
    expect(requestLog.length, 8);
    expect(find.textContaining('Access ended.'), findsOneWidget);
    expect(find.text('unfinished'), findsNothing);
    expect(find.textContaining('visible'), findsNothing);
    await resume();
    expect(requestLog.length, 8);
  });

  testWidgets('public apps do not opt users into automatic reads', (t) async {
    await t.pumpWidget(
      Application(
        request: (message) async =>
            message['action'] == 'open' ? {'root': table} : {'rows': []},
      ),
    );
    await t.pumpAndSettle();
    expect(find.text('Refresh on return'), findsNothing);
  });
}
