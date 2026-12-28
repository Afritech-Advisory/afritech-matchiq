-- "Find the moment": one row per key moment that has a key frame.
-- Input table `moments` (built by afritech_matchdata.dashboard.moments_table) with columns:
--   id, match_id, period, game_clock, phase, team, player, title, read,
--   opponents_bypassed (NULL when the ball was not seen at both ends),
--   cutback ('available' | 'taken' | 'missed' | 'none' | NULL),
--   checked_before_receiving ('yes' | 'no' | 'not visible' | NULL),
--   source, still, clip
--   and, from v1.2 (all optional): minute, action, jersey, defenders_bypassed, lines_broken,
--   midfield_line_broken, control_state, directness, zone, goal_start, back_four_bypassed,
--   back_three_bypassed; from v1.3: ball_lost, half ('own half' | 'opposition half'), arrived;
--   from v1.4: set_piece ('free kick' | 'corner' | 'throw-in' | 'penalty' | 'none'), video_time_s
-- Parameters are bound by the dashboard build, one chip each; NULL means "any".
SELECT id, match_id, period, game_clock, phase, team, player, title, read,
       opponents_bypassed, cutback, checked_before_receiving, source, still, clip,
       minute, action, jersey, defenders_bypassed, lines_broken, midfield_line_broken,
       control_state, directness, zone, goal_start, back_four_bypassed, back_three_bypassed,
       ball_lost, half, arrived, set_piece
FROM moments
WHERE ($phase IS NULL OR phase = $phase)
  AND ($player IS NULL OR player = $player)
  AND ($team IS NULL OR team = $team)
  AND ($min_bypassed IS NULL OR opponents_bypassed >= $min_bypassed)
  AND ($cutback IS NULL OR cutback = 'available' OR cutback = 'taken' OR NOT $cutback)
  AND ($checked IS NULL OR checked_before_receiving = 'yes' OR NOT $checked)
-- by the film when every moment of a period has a time on it, else by the match clock
ORDER BY period, CASE WHEN count(video_time_s) OVER (PARTITION BY period) = count(*) OVER (PARTITION BY period) THEN video_time_s END,
         CAST(split_part(game_clock, ':', 1) AS INTEGER), CAST(split_part(game_clock, ':', 2) AS INTEGER), video_time_s;
