import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/storage_inspector.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets(
    'Storage inspection and simulated receipts are detached from canvas actions',
    (t) async {
      await t.binding.setSurfaceSize(const Size(380, 720));
      addTearDown(() => t.binding.setSurfaceSize(null));
      final choices = <String>[];
      await t.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: StorageInspector(
              collections: const [
                {
                  'provider': 'replica',
                  'model': 'Activity',
                  'operations': [
                    {'function': 'record', 'method': 'add', 'effect': 'write'},
                    {
                      'function': 'recent',
                      'method': 'snapshots',
                      'effect': 'read',
                    },
                    {
                      'function': 'other',
                      'method': 'unknown',
                      'effect': 'unknown',
                    },
                  ],
                },
                {'provider': 'dynamodb', 'model': 'Activity', 'operations': []},
              ],
              tools: const {'record': 'block_1'},
              outputs: const {
                'recent': ['title', 'occurred'],
              },
              onSelect: choices.add,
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

      await tap('Data and sync');
      expect(find.textContaining('Queue locally'), findsOneWidget);
      expect(
        find.textContaining('Public result · title, occurred'),
        findsOneWidget,
      );
      expect(find.textContaining('Effect unknown'), findsOneWidget);
      expect(find.textContaining('Access unknown'), findsOneWidget);
      expect(find.textContaining('AWS DynamoDB'), findsOneWidget);
      await tap('Explore offline sync');
      expect(find.textContaining('No receipt yet'), findsOneWidget);
      await tap('Confirmed');
      expect(find.textContaining('09:10'), findsOneWidget);
      await tap('Conflict');
      expect(find.textContaining('Newer revision preserved'), findsOneWidget);
      await tap('Failed');
      expect(find.textContaining('Change rejected'), findsOneWidget);
      await tap('Parent rejected');
      expect(find.textContaining('Never relink it by title'), findsOneWidget);
      await tap('Close');
      expect(choices, isEmpty);
      await tap('Data and sync');
      await tap('record → .add');
      expect(choices, ['block_1']);
    },
  );
}
