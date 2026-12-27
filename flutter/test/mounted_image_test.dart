import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

const dot =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNQcGgAAAFkAOHHE8n2AAAAAElFTkSuQmCC';

void main() {
  testWidgets(
    'Small screens render the approved raster with alt and no lookup',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(320, 640);
      addTearDown(t.view.reset);
      final calls = <Data>[];
      await t.pumpWidget(
        Application(
          request: (message) async {
            calls.add(message);
            return {
              'root': {
                'kind': 'column',
                'children': [
                  {'kind': 'image', 'alt': 'Workbench', 'png': dot},
                  {'kind': 'image', 'alt': '', 'png': dot},
                  {'kind': 'image', 'alt': 'Missing'},
                  {'kind': 'image', 'alt': ''},
                  {'kind': 'image', 'alt': 'Invalid', 'png': '!'},
                ],
              },
            };
          },
        ),
      );
      await t.pumpAndSettle();
      final images = find.byType(Image);
      expect(images, findsNWidgets(2));
      expect(t.widget<Image>(images.first).image, isA<MemoryImage>());
      expect(t.widget<Image>(images.last).excludeFromSemantics, isTrue);
      expect(find.bySemanticsLabel('Workbench'), findsOneWidget);
      expect(find.text('Image unavailable. Missing'), findsOneWidget);
      expect(find.text('Image unavailable. Invalid'), findsOneWidget);
      expect(find.textContaining('Image unavailable.'), findsNWidgets(2));
      expect(calls, [
        {'action': 'open'},
      ]);
    },
  );
}
