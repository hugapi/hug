import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets(
    'sign-in clears rejected credentials and revocation retires the page',
    (tester) async {
      final calls = <Data>[];
      await tester.pumpWidget(
        Application(
          request: (message) async {
            calls.add(message);
            if (message['action'] == 'open') return {'sign_in': '/review'};
            if (message['authorization'] == 'good') {
              return {
                'access': 'session',
                'root': {
                  'kind': 'form',
                  'title': 'Approve',
                  'id': 'approve',
                  'button': 'Save',
                  'fields': [],
                },
              };
            }
            return {'denied': true};
          },
        ),
      );
      await tester.pumpAndSettle();
      expect(calls, [
        {'action': 'open'},
      ]);
      expect(find.text('Approve'), findsNothing);
      for (final value in ['bad', 'good']) {
        expect(
          tester.widget<TextField>(find.byType(TextField)).obscureText,
          isTrue,
        );
        await tester.enterText(find.byType(TextField), value);
        await tester.tap(find.text('Sign in'));
        await tester.pumpAndSettle();
        expect(find.text(value), findsNothing);
      }
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(calls.length, 4);
      expect(calls.last, {
        'action': 'submit',
        'id': 'approve',
        'values': {},
        'access': 'session',
      });
      expect(find.textContaining('Access ended'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
    },
  );
}
