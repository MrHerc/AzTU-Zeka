-- Task 49 (I-06, V9): a department head's or a dean's office's grant always names its scope. An unscoped one covered the
-- whole university (journal/repo.dept_head_covers); from now on it covers nothing, and no new one is written. Existing
-- unscoped grants stay as they are (manage.py status counts them) until an administrator replaces them with scoped
-- ones. The academic office's unscoped grant keeps meaning the whole university.
CREATE TRIGGER IF NOT EXISTS role_grants_scope_insert BEFORE INSERT ON role_grants
WHEN new.role IN ('dept_head', 'office') AND (new.scope_type IS NULL OR new.scope_id IS NULL)
BEGIN SELECT RAISE(ABORT, 'a dept_head or office grant names its scope'); END;
CREATE TRIGGER IF NOT EXISTS role_grants_scope_update BEFORE UPDATE OF role, scope_type, scope_id ON role_grants
WHEN new.role IN ('dept_head', 'office') AND (new.scope_type IS NULL OR new.scope_id IS NULL)
BEGIN SELECT RAISE(ABORT, 'a dept_head or office grant names its scope'); END;

-- Task 49 (SA-02): the administrator is a technical role; one account never holds it with an academic role (teacher,
-- department head, dean's office, academic office), as its primary role or a grant, in either order.
CREATE TRIGGER IF NOT EXISTS role_grants_no_admin_mix BEFORE INSERT ON role_grants
WHEN (new.role = 'admin' AND (EXISTS (SELECT 1 FROM users WHERE id = new.user_id AND role IN ('teacher', 'dept_head', 'office', 'academic_office'))
                              OR EXISTS (SELECT 1 FROM role_grants WHERE user_id = new.user_id
                                         AND role IN ('teacher', 'dept_head', 'office', 'academic_office'))))
  OR (new.role IN ('teacher', 'dept_head', 'office', 'academic_office')
      AND (EXISTS (SELECT 1 FROM users WHERE id = new.user_id AND role = 'admin')
           OR EXISTS (SELECT 1 FROM role_grants WHERE user_id = new.user_id AND role = 'admin')))
BEGIN SELECT RAISE(ABORT, 'an administrator holds no academic role'); END;
CREATE TRIGGER IF NOT EXISTS role_grants_no_admin_mix_update BEFORE UPDATE OF role, user_id ON role_grants
WHEN (new.role = 'admin' AND (EXISTS (SELECT 1 FROM users WHERE id = new.user_id AND role IN ('teacher', 'dept_head', 'office', 'academic_office'))
                              OR EXISTS (SELECT 1 FROM role_grants WHERE user_id = new.user_id AND id <> new.id
                                         AND role IN ('teacher', 'dept_head', 'office', 'academic_office'))))
  OR (new.role IN ('teacher', 'dept_head', 'office', 'academic_office')
      AND (EXISTS (SELECT 1 FROM users WHERE id = new.user_id AND role = 'admin')
           OR EXISTS (SELECT 1 FROM role_grants WHERE user_id = new.user_id AND id <> new.id AND role = 'admin')))
BEGIN SELECT RAISE(ABORT, 'an administrator holds no academic role'); END;
CREATE TRIGGER IF NOT EXISTS users_no_admin_mix BEFORE UPDATE OF role ON users
WHEN (new.role = 'admin' AND EXISTS (SELECT 1 FROM role_grants WHERE user_id = new.id
                                     AND role IN ('teacher', 'dept_head', 'office', 'academic_office')))
  OR (new.role IN ('teacher', 'dept_head', 'office', 'academic_office')
      AND EXISTS (SELECT 1 FROM role_grants WHERE user_id = new.id AND role = 'admin'))
BEGIN SELECT RAISE(ABORT, 'an administrator holds no academic role'); END;
