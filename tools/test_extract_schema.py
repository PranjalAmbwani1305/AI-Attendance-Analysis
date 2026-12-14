"""Tests for extract_schema.py. Uses ONLY synthetic data."""
import extract_schema as ex

SYNTHETIC_DUMP = r"""
-- fake dump
/*!40101 SET NAMES utf8mb4 */;
CREATE TABLE `departments` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL COMMENT 'Dept name, e.g. (HR)',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE `employees` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `emp_code` varchar(20) NOT NULL,
  `department_id` int(11) DEFAULT NULL,
  `status` enum('active','inactive') NOT NULL DEFAULT 'active',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_code` (`emp_code`),
  KEY `idx_dept` (`department_id`),
  CONSTRAINT `fk_emp_dept` FOREIGN KEY (`department_id`) REFERENCES `departments` (`id`) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE `attendance_logs` (
  `id` bigint(20) NOT NULL,
  `employee_id` int(11) NOT NULL,
  `shift_id` int(11) DEFAULT NULL,
  `work_date` date NOT NULL,
  `in_time` datetime DEFAULT NULL,
  `out_time` datetime DEFAULT NULL,
  `status` varchar(10) DEFAULT 'P'
) ENGINE=InnoDB;

CREATE TABLE `shifts` (
  `id` int(11) NOT NULL,
  `shift_name` varchar(30)
);

ALTER TABLE `attendance_logs`
  ADD PRIMARY KEY (`id`),
  ADD KEY `idx_emp_date` (`employee_id`,`work_date`),
  ADD CONSTRAINT `fk_att_emp` FOREIGN KEY (`employee_id`) REFERENCES `employees` (`id`);
ALTER TABLE `attendance_logs` MODIFY `id` bigint(20) NOT NULL AUTO_INCREMENT;

CREATE VIEW `v_daily` AS SELECT 1;

INSERT INTO `employees` VALUES (1,'SECRET_EMP_001',1,'active'),(2,'SECRET; (tricky), name',1,'active');
INSERT INTO `attendance_logs` VALUES (1,1,NULL,'2099-01-01','2099-01-01 09:00:00',NULL,'SECRET_STATUS');
"""


def parse():
    return ex.parse_dump(SYNTHETIC_DUMP)


def test_tables_found():
    tables, views, _, _ = parse()
    assert set(tables) == {"departments", "employees", "attendance_logs", "shifts"}
    assert views == ["v_daily"]


def test_columns_and_pk():
    t = parse()[0]
    assert list(t["employees"]["columns"]) == ["id", "emp_code", "department_id", "status"]
    assert t["employees"]["pk"] == ["id"]
    assert t["employees"]["columns"]["id"]["auto_increment"] is True
    assert t["departments"]["columns"]["name"]["comment"] == "Dept name, e.g. (HR)"


def test_declared_fk_inline_and_alter():
    t = parse()[0]
    fk = t["employees"]["fks"][0]
    assert fk["ref_table"] == "departments" and fk["on_delete"] == "SET NULL" and fk["on_update"] == "CASCADE"
    assert t["attendance_logs"]["fks"][0]["ref_table"] == "employees"


def test_alter_pk_index_and_autoinc():
    t = parse()[0]["attendance_logs"]
    assert t["pk"] == ["id"]
    assert t["columns"]["id"]["auto_increment"] is True
    assert any(ix["cols"] == ["employee_id", "work_date"] for ix in t["indexes"])


def test_insert_counted_not_read():
    t = parse()[0]
    assert t["employees"]["inserts"] == 1  # one statement, two rows: rows are never counted
    assert t["attendance_logs"]["inserts"] == 1


def test_inferred_relationship_only_for_undeclared():
    inferred = ex.infer_relationships(parse()[0])
    pairs = {(r["table"], r["col"], r["ref_table"]) for r in inferred}
    assert ("attendance_logs", "shift_id", "shifts") in pairs
    assert ("employees", "department_id", "departments") not in pairs  # already declared
    assert ("attendance_logs", "employee_id", "employees") not in pairs


def test_attendance_candidates():
    names = {n for n, _, _ in ex.attendance_candidates(parse()[0])}
    assert "attendance_logs" in names and "shifts" in names


def test_report_never_contains_row_data():
    report = ex.render(*parse())
    for forbidden in ("SECRET_EMP_001", "SECRET_STATUS", "SECRET;", "tricky), name", "2099-01-01"):
        assert forbidden not in report
    assert "attendance_logs" in report
