import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  for (final success in [true, false]) {
    testWidgets(
      'sign out removes guarded content before reply, confirmation: $success',
      (tester) async {
        final signOut = Completer<Data>();
        final requests = <Data>[];
        await tester.pumpWidget(
          Application(
            request: (message) async {
              requests.add(message);
              switch (message['action']) {
                case 'open':
                  return {'sign_in': '/'};
                case 'sign_in':
                  return {
                    'access': 'Kim session',
                    'can_sign_out': true,
                    'root': {'kind': 'heading', 'text': 'Workshop for Kim'},
                  };
                case 'sign_out':
                  return signOut.future;
              }
              throw StateError('Unexpected application request.');
            },
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Sign out'), findsNothing);
        expect(
          tester.widget<TextField>(find.byType(TextField)).autofillHints,
          isNull,
        );
        await tester.enterText(find.byType(TextField), 'Test A');
        await tester.tap(find.text('Sign in'));
        await tester.pumpAndSettle();
        expect(find.text('Workshop for Kim'), findsOneWidget);
        await tester.tap(find.text('Sign out'));
        await tester.pumpAndSettle();
        expect(find.text('Workshop for Kim'), findsNothing);
        expect(find.text('Signing out…'), findsOneWidget);
        expect(requests.last, {'action': 'sign_out', 'access': 'Kim session'});
        if (success) {
          signOut.complete({'signed_out': true});
        } else {
          signOut.completeError(StateError('No network.'));
        }
        await tester.pumpAndSettle();
        expect(find.text('Workshop for Kim'), findsNothing);
        expect(
          find.textContaining(success ? 'Signed out.' : 'Could not confirm'),
          findsOneWidget,
        );
        expect(requests.length, 3);
      },
    );
  }
}
