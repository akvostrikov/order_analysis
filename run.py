import config
from src.analyzer import OrderAnalyzer

def main():
    analyzer = OrderAnalyzer(config)
    analyzer.process_all()
    analyzer.save_report()
    analyzer.print_summary()

if __name__ == "__main__":
    main()