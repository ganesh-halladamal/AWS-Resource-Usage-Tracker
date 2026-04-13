#!/bin/bash

# AWS Resource Usage Tracker - Cron Job Setup Script
# This script sets up automated daily execution of the resource tracker

set -e

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_PATH=$(which python3)
LOG_DIR="/var/log/aws-resource-tracker"
REPORTS_DIR="/var/aws-resource-tracker/reports"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if running as root
check_root() {
    if [[ $EUID -eq 0 ]]; then
        print_warning "Running as root. Consider running as a dedicated user."
    fi
}

# Create necessary directories
create_directories() {
    print_status "Creating necessary directories..."
    
    sudo mkdir -p "$LOG_DIR"
    sudo mkdir -p "$REPORTS_DIR"
    
    # Set permissions
    sudo chown -R $USER:$USER "$LOG_DIR"
    sudo chown -R $USER:$USER "$REPORTS_DIR"
    sudo chmod 755 "$LOG_DIR"
    sudo chmod 755 "$REPORTS_DIR"
    
    print_status "Directories created successfully."
}

# Install dependencies
install_dependencies() {
    print_status "Installing Python dependencies..."
    
    cd "$SCRIPT_DIR"
    
    if [[ -f "requirements.txt" ]]; then
        $PYTHON_PATH -m pip install -r requirements.txt
        print_status "Dependencies installed successfully."
    else
        print_error "requirements.txt not found!"
        exit 1
    fi
}

# Test the script
test_script() {
    print_status "Testing the AWS Resource Tracker script..."
    
    cd "$SCRIPT_DIR"
    
    # Test with --help to ensure script is executable
    if $PYTHON_PATH main.py --help > /dev/null 2>&1; then
        print_status "Script test passed."
    else
        print_error "Script test failed. Please check the script and dependencies."
        exit 1
    fi
}

# Create log rotation configuration
setup_logrotate() {
    print_status "Setting up log rotation..."
    
    cat << EOF | sudo tee /etc/logrotate.d/aws-resource-tracker
$LOG_DIR/*.log {
    daily
    missingok
    rotate 30
    compress
    delaycompress
    notifempty
    create 644 $USER $USER
    postrotate
        # Send HUP signal to restart logging if needed
    endscript
}
EOF
    
    print_status "Log rotation configured."
}

# Create cron job
setup_cron_job() {
    print_status "Setting up cron job..."
    
    # Get current crontab
    local temp_cron=$(mktemp)
    crontab -l > "$temp_cron" 2>/dev/null || true
    
    # Check if cron job already exists
    if grep -q "aws-resource-tracker" "$temp_cron" 2>/dev/null; then
        print_warning "Cron job already exists. Removing old entry..."
        grep -v "aws-resource-tracker" "$temp_cron" > "${temp_cron}.new"
        mv "${temp_cron}.new" "$temp_cron"
    fi
    
    # Add new cron job (runs daily at 9 AM UTC)
    cat << EOF >> "$temp_cron"

# AWS Resource Usage Tracker - Daily scan at 9 AM UTC
0 9 * * * cd $SCRIPT_DIR && $PYTHON_PATH main.py --regions us-east-1 us-west-2 --output-dir $REPORTS_DIR >> $LOG_DIR/aws-tracker.log 2>&1
EOF
    
    # Install new crontab
    crontab "$temp_cron"
    rm "$temp_cron"
    
    print_status "Cron job installed successfully."
    print_status "The tracker will run daily at 9:00 AM UTC."
}

# Create additional cron variations
setup_additional_crons() {
    print_status "Setting up additional cron job options..."
    
    local temp_cron=$(mktemp)
    crontab -l > "$temp_cron" 2>/dev/null || true
    
    echo "# Additional AWS Resource Tracker cron jobs (commented out - uncomment as needed):" >> "$temp_cron"
    
    # Hourly check for critical resources (commented out)
    echo "#0 * * * * cd $SCRIPT_DIR && $PYTHON_PATH main.py --regions us-east-1 --format json --no-slack --output-dir $REPORTS_DIR/hourly >> $LOG_DIR/aws-tracker-hourly.log 2>&1" >> "$temp_cron"
    
    # Weekly comprehensive report (Sundays at 10 AM UTC) (commented out)
    echo "#0 10 * * 0 cd $SCRIPT_DIR && $PYTHON_PATH main.py --regions us-east-1 us-west-2 eu-west-1 --format csv --output-dir $REPORTS_DIR/weekly >> $LOG_DIR/aws-tracker-weekly.log 2>&1" >> "$temp_cron"
    
    # Monthly cleanup (1st of month at 2 AM UTC) - DRY RUN ONLY (commented out)
    echo "#0 2 1 * * cd $SCRIPT_DIR && $PYTHON_PATH cleanup.py --dry-run --regions us-east-1 us-west-2 >> $LOG_DIR/aws-tracker-cleanup.log 2>&1" >> "$temp_cron"
    
    crontab "$temp_cron"
    rm "$temp_cron"
    
    print_status "Additional cron job templates added (commented out)."
}

# Create systemd service (alternative to cron)
setup_systemd_service() {
    print_status "Creating systemd service (alternative to cron)..."
    
    local service_file="/etc/systemd/system/aws-resource-tracker.service"
    local timer_file="/etc/systemd/system/aws-resource-tracker.timer"
    
    # Create service file
    cat << EOF | sudo tee "$service_file"
[Unit]
Description=AWS Resource Usage Tracker
After=network.target

[Service]
Type=oneshot
User=$USER
WorkingDirectory=$SCRIPT_DIR
ExecStart=$PYTHON_PATH $SCRIPT_DIR/main.py --regions us-east-1 us-west-2 --output-dir $REPORTS_DIR
StandardOutput=append:$LOG_DIR/aws-tracker-service.log
StandardError=append:$LOG_DIR/aws-tracker-service.log

[Install]
WantedBy=multi-user.target
EOF
    
    # Create timer file
    cat << EOF | sudo tee "$timer_file"
[Unit]
Description=Run AWS Resource Usage Tracker daily
Requires=aws-resource-tracker.service

[Timer]
OnCalendar=*-*-* 09:00:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
    
    # Reload systemd and enable timer
    sudo systemctl daemon-reload
    sudo systemctl enable aws-resource-tracker.timer
    sudo systemctl start aws-resource-tracker.timer
    
    print_status "Systemd service and timer created and enabled."
    print_status "Check status with: systemctl status aws-resource-tracker.timer"
}

# Create monitoring script
create_monitoring_script() {
    print_status "Creating monitoring script..."
    
    cat << 'EOF' > "$SCRIPT_DIR/monitor.sh"
#!/bin/bash

# AWS Resource Usage Tracker - Monitoring Script

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="/var/log/aws-resource-tracker"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check last run status
check_last_run() {
    local log_file="$LOG_DIR/aws-tracker.log"
    
    if [[ -f "$log_file" ]]; then
        local last_run=$(tail -n 20 "$log_file" | grep -E "Scan Summary|ERROR" | tail -n 1)
        if [[ -n "$last_run" ]]; then
            echo "Last run status:"
            echo "$last_run"
        else
            print_warning "No recent run status found in logs."
        fi
    else
        print_warning "Log file not found: $log_file"
    fi
}

# Check cron job status
check_cron_status() {
    print_status "Cron job status:"
    crontab -l | grep aws-resource-tracker || print_warning "No cron job found."
}

# Check systemd timer status
check_systemd_status() {
    if systemctl list-timers | grep -q aws-resource-tracker; then
        print_status "Systemd timer status:"
        systemctl status aws-resource-tracker.timer --no-pager
    else
        print_warning "Systemd timer not found."
    fi
}

# Check log files
check_logs() {
    print_status "Recent log entries:"
    if [[ -f "$LOG_DIR/aws-tracker.log" ]]; then
        tail -n 10 "$LOG_DIR/aws-tracker.log"
    else
        print_warning "Log file not found."
    fi
}

# Main
echo "AWS Resource Usage Tracker - Monitoring"
echo "======================================"
check_last_run
echo
check_cron_status
echo
check_systemd_status
echo
check_logs
EOF
    
    chmod +x "$SCRIPT_DIR/monitor.sh"
    print_status "Monitoring script created: $SCRIPT_DIR/monitor.sh"
}

# Main execution
main() {
    echo "AWS Resource Usage Tracker - Cron Job Setup"
    echo "=========================================="
    echo
    
    check_root
    
    # Prompt for setup type
    echo "Choose setup type:"
    echo "1) Cron job (recommended)"
    echo "2) Systemd timer"
    echo "3) Both"
    echo "4) Only setup directories and dependencies"
    echo -n "Enter choice [1-4]: "
    read -r choice
    
    case $choice in
        1)
            create_directories
            install_dependencies
            test_script
            setup_logrotate
            setup_cron_job
            setup_additional_crons
            create_monitoring_script
            ;;
        2)
            create_directories
            install_dependencies
            test_script
            setup_systemd_service
            create_monitoring_script
            ;;
        3)
            create_directories
            install_dependencies
            test_script
            setup_logrotate
            setup_cron_job
            setup_additional_crons
            setup_systemd_service
            create_monitoring_script
            ;;
        4)
            create_directories
            install_dependencies
            test_script
            ;;
        *)
            print_error "Invalid choice. Exiting."
            exit 1
            ;;
    esac
    
    echo
    print_status "Setup completed successfully!"
    echo
    print_status "Next steps:"
    echo "1. Ensure your AWS credentials are configured"
    echo "2. Set up your .env file with proper configuration"
    echo "3. Run 'python main.py --help' to test the script"
    echo "4. Check logs with: tail -f $LOG_DIR/aws-tracker.log"
    echo "5. Monitor with: $SCRIPT_DIR/monitor.sh"
    echo
    print_warning "Remember to configure your Slack webhook URL for notifications!"
}

# Run main function
main "$@"
