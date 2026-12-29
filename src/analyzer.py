import logging
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

class FileValidationError(Exception):
    """Файл прочитан, но его содержимое не подходит для анализа."""
    
class OrderAnalyzer:
    REPORT_COLUMNS = ["file_name", "total_revenue", "average_check", "orders_count"]

    def __init__(self, settings):
        self.data_dir = Path(settings.DATA_DIR)
        self.reports_dir = Path(settings.REPORTS_DIR)
        self.logs_dir = Path(settings.LOGS_DIR)
        self.output_file = settings.OUTPUT_FILE
        self.log_file = settings.LOG_FILE
        self.status_column = settings.STATUS_COLUMN
        self.amount_column = settings.AMOUNT_COLUMN
        self.target_status = settings.TARGET_STATUS
        self.required_columns = list(settings.REQUIRED_COLUMNS)

        self.results: List[Dict] = []
        self.processed_files = 0
        self.failed_files = 0
        self.report_path: Optional[Path] = None

        self._prepare_dirs()
        self.logger = self._setup_logger()

    def _prepare_dirs(self) -> None:
        for folder in (self.data_dir, self.reports_dir, self.logs_dir):
            folder.mkdir(parents=True, exist_ok=True)

    def _setup_logger(self) -> logging.Logger:
        logger = logging.getLogger("OrderAnalyzer")
        logger.setLevel(logging.WARNING)
        logger.propagate = False
        if not logger.handlers:
            handler = logging.FileHandler(
                self.logs_dir / self.log_file, mode="w", encoding="utf-8", delay=True
            )
            handler.setFormatter(logging.Formatter(
                "%(asctime)s | %(levelname)s | %(message)s", "%Y-%m-%d %H:%M:%S"
            ))
            logger.addHandler(handler)
        return logger

    def _validate(self, df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            raise FileValidationError("файл не содержит строк с данными")

        missing = [col for col in self.required_columns if col not in df.columns]
        if missing:
            raise FileValidationError(f"отсутствуют обязательные колонки: {missing}")

        amounts = pd.to_numeric(df[self.amount_column], errors="coerce")
        bad_mask = amounts.isna() & df[self.amount_column].notna()
        if bad_mask.any():
            bad_lines = (df.index[bad_mask][:5] + 2).tolist()  # +2: заголовок и счёт с 1
            raise FileValidationError(
                f"нечисловые значения в колонке '{self.amount_column}' "
                f"(строки файла: {bad_lines}, всего: {int(bad_mask.sum())})"
            )

        df[self.amount_column] = amounts
        return df

    def find_files(self) -> List[Path]:
        return sorted(p for p in self.data_dir.glob("*.csv") if p.is_file())

    def load_file(self, path: Path) -> Optional[pd.DataFrame]:
        try:
            df = pd.read_csv(path)
            return self._validate(df)
        except pd.errors.EmptyDataError:
            self.logger.error(f"{path.name}: файл пуст")
        except pd.errors.ParserError as exc:
            self.logger.error(f"{path.name}: неверный формат CSV ({exc})")
        except UnicodeDecodeError:
            self.logger.error(f"{path.name}: не удалось прочитать файл (неверная кодировка)")
        except FileValidationError as exc:
            self.logger.error(f"{path.name}: {exc}")
        except Exception as exc:
            self.logger.exception(f"{path.name}: непредвиденная ошибка при чтении: {exc}")
        return None

    def filter_delivered(self, df: pd.DataFrame) -> pd.DataFrame:
        mask = df[self.status_column].astype(str).str.strip() == self.target_status
        return df.loc[mask]

    def calculate_metrics(self, df: pd.DataFrame) -> Dict:
        amounts = df[self.amount_column]
        orders_count = int(len(df))
        total_revenue = float(amounts.sum()) if orders_count else 0.0
        average_check = float(amounts.mean()) if amounts.notna().any() else 0.0
        return {
            "total_revenue": round(total_revenue, 2),
            "average_check": round(average_check, 2),
            "orders_count": orders_count,
        }

    def process_file(self, path: Path) -> Optional[Dict]:
        df = self.load_file(path)
        if df is None:
            return None
        try:
            delivered = self.filter_delivered(df)
            metrics = self.calculate_metrics(delivered)
            return {"file_name": path.name, **metrics}
        except Exception as exc:
            self.logger.exception(f"{path.name}: ошибка при обработке: {exc}")
            return None

    def process_all(self) -> List[Dict]:
        files = self.find_files()
        if not files:
            self.logger.warning(f"В папке {self.data_dir} не найдено CSV-файлов")

        for path in files:
            result = self.process_file(path)
            if result is None:
                self.failed_files += 1
            else:
                self.results.append(result)
                self.processed_files += 1
        return self.results

    def save_report(self) -> Optional[Path]:
        path = self.reports_dir / self.output_file
        try:
            report = pd.DataFrame(self.results, columns=self.REPORT_COLUMNS)
            report.to_csv(path, index=False, encoding="utf-8")
            self.report_path = path
        except OSError as exc:
            self.logger.error(f"Не удалось сохранить отчёт {path}: {exc}")
        return self.report_path

    def print_summary(self) -> None:
        print(f"Обработано файлов: {self.processed_files}")
        print(f"Файлов с ошибками: {self.failed_files}")
        if self.report_path:
            print(f"Отчёт сохранён: {self.report_path}")
        if self.failed_files:
            print(f"Подробности ошибок: {self.logs_dir / self.log_file}")