import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/explorer.dart' show blankPlan;
import 'package:hug_studio_flutter/visual_design.dart';

void main() {
  test('Page sketches retain nesting and text without inventing bindings', () {
    final sketch = VisualDesign(blankPlan({})['visual']);
    expect(sketch.pageSketch, throwsFormatException);
    final row = sketch.insert('row');
    expect(sketch.pageSketch, throwsFormatException);
    sketch.insert('text', parent: row);
    sketch.insert('heading');
    final snapshot = jsonEncode(sketch.draft);
    expect(sketch.pageSketch(), {
      'kind': 'column',
      'children': [
        {'kind': 'heading', 'level': 1, 'text': 'Heading'},
        {
          'kind': 'row',
          'children': [
            {'kind': 'text', 'text': 'Add instructions'},
          ],
        },
      ],
    });
    expect(jsonEncode(sketch.draft), snapshot);
    sketch.blocks.first['variants'] = {
      'narrow': {'visible': false},
    };
    expect(sketch.pageSketch, throwsFormatException);
    sketch.blocks.first.remove('variants');
    sketch.insert('spacer');
    expect(sketch.pageSketch, throwsFormatException);
    sketch.step(redo: false);
    expect(jsonEncode(sketch.draft), snapshot);
    sketch.draft['layout'] = 'grid';
    expect(sketch.pageSketch, throwsFormatException);
  });
}
