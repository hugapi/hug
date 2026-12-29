import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/explorer.dart' show blankPlan;
import 'package:hug_studio_flutter/visual_design.dart';

void main() {
  test('Copy just a display group without losing bindings or variants', () {
    final sketch = VisualDesign(blankPlan({})['visual']);
    final row = sketch.insert('row');
    sketch.insert('text', parent: row);
    final other = sketch.insert('heading');
    sketch.source.remove('blank');
    final old = jsonEncode(sketch.draft);
    final copy = sketch.pageSketch(group: row);
    expect(copy['children'].single['kind'], 'row');
    expect(
      copy['children'].single['children'].single['text'],
      'Add instructions',
    );
    expect(jsonEncode(sketch.draft), old);
    expect(() => sketch.pageSketch(group: other), throwsFormatException);
    final group = sketch.blocks.last;
    group['variants'] = {
      'narrow': {'visible': false},
    };
    expect(() => sketch.pageSketch(group: row), throwsFormatException);
    group.remove('variants');
    group['children'].add({
      'kind': 'tool',
      'id': 'tool_1',
      'target': 'file.py:save',
    });
    expect(() => sketch.pageSketch(group: row), throwsFormatException);
  });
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
