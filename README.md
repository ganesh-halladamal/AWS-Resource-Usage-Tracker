# AWS Resource Usage Tracker

A production-ready Python application that identifies unused or underutilized AWS resources and helps optimize cloud costs.

## Features

- **Multi-Resource Scanning**: Analyzes EC2 instances, EBS volumes, and Elastic IPs
- **CloudWatch Integration**: Fetches CPU utilization and network metrics
- **Smart Thresholds**: Configurable thresholds for identifying idle resources
- **Slack Notifications**: Real-time alerts with detailed resource information
- **Flexible Reporting**: Generate reports in JSON or CSV format
- **Multi-Region Support**: Scan resources across multiple AWS regions
- **Tag-Based Filtering**: Ignore resources based on custom tags
- **Automated Cleanup**: Optional automated resource cleanup capabilities

## Architecture

```
aws-resource-usage-tracker/
|-- main.py                 # Main entry point
|-- ec2_checker.py          # EC2 instance analysis
|-- ebs_checker.py          # EBS volume analysis
|-- eip_checker.py          # Elastic IP analysis
|-- cloudwatch_utils.py     # CloudWatch metrics utilities
|-- slack_notifier.py       # Slack notification system
|-- config.py              # Configuration management
|-- requirements.txt       # Python dependencies
|-- setup.py               # Package setup
|-- .env.example          # Environment variables template
|-- README.md             # Documentation
```

## Installation

### Prerequisites

- Python 3.8+
- AWS CLI configured with appropriate permissions
- Slack Incoming Webhook URL (optional)

### Setup

1. **Clone the repository**:
   ```bash
   git clone <repository-url>
   cd aws-resource-usage-tracker
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**:
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

4. **Set up AWS credentials**:
   ```bash
   aws configure
   ```

## Configuration

### Environment Variables

Create a `.env` file based on `.env.example`:

```bash
# AWS Configuration
AWS_DEFAULT_REGION=us-east-1
AWS_PROFILE=default

# Resource Analysis Thresholds
CPU_THRESHOLD=5.0
IDLE_DAYS=7

# Resource Filtering
IGNORE_TAGS=production,critical,do-not-stop,do-not-delete,do-not-release

# Slack Configuration
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/SLACK/WEBHOOK
SLACK_CHANNEL=#aws-alerts
SLACK_USERNAME=AWS Resource Tracker
SLACK_ICON_EMOJI=:aws:

# Alert Configuration
MAX_ALERTS_PER_MESSAGE=50
SEND_SUMMARY_ONLY=false

# Logging Configuration
LOG_LEVEL=INFO
```

### AWS IAM Permissions

The application requires the following AWS permissions:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "ec2:DescribeInstances",
                "ec2:DescribeVolumes",
                "ec2:DescribeAddresses",
                "ec2:DescribeNetworkInterfaces",
                "ec2:DescribeTags",
                "ec2:StopInstances",
                "ec2:DeleteVolume",
                "ec2:ReleaseAddress",
                "ec2:CreateSnapshot",
                "cloudwatch:GetMetricStatistics"
            ],
            "Resource": "*"
        }
    ]
}
```

## Usage

### Basic Usage

```bash
# Scan all resources in default region
python main.py

# Scan specific regions
python main.py --regions us-east-1 us-west-2

# Generate CSV report
python main.py --format csv

# Skip Slack notifications
python main.py --no-slack

# Specify output directory
python main.py --output-dir /path/to/reports
```

### Advanced Usage

```bash
# Install as package
pip install -e .

# Use as command
aws-resource-tracker --regions us-east-1 us-west-2 --format json
```

## Resource Analysis

### EC2 Instances

- **Stopped instances**: Marked as "unused"
- **Low CPU utilization**: Below threshold (default 5%) for specified days
- **No network activity**: Zero network I/O for specified days
- **Cost estimation**: Based on instance type and regional pricing

### EBS Volumes

- **Unattached volumes**: Not attached to any instance
- **Idle volumes**: Attached to stopped instances
- **No I/O activity**: Zero read/write operations for specified days
- **Cost estimation**: Based on volume type and size

### Elastic IPs

- **Unassociated IPs**: Not associated with any resource
- **Associated with stopped instances**: Charged but not in use
- **Cost estimation**: $0.005/hour for unassociated IPs

## Slack Integration

### Setting up Slack Notifications

1. **Create a Slack App**:
   - Go to https://api.slack.com/apps
   - Create a new app
   - Enable Incoming Webhooks

2. **Create Webhook URL**:
   - Add a webhook to your workspace
   - Copy the webhook URL to your `.env` file

3. **Configure Channel**:
   - Set the target channel in `SLACK_CHANNEL`
   - Customize username and emoji if desired

### Alert Format

Slack alerts include:
- Summary statistics
- Color-coded severity indicators
- Detailed resource information
- Cost savings estimates
- Regional breakdown

## Automation

### Cron Job Setup

Add to your crontab for daily execution:

```bash
# Run daily at 9 AM UTC
0 9 * * * /usr/bin/python3 /path/to/aws-resource-usage-tracker/main.py --regions us-east-1 us-west-2 >> /var/log/aws-tracker.log 2>&1
```

### Automated Cleanup (Optional)

Enable automated cleanup with caution:

```python
from ec2_checker import EC2Checker
from ebs_checker import EBSChecker
from eip_checker import EIPChecker

# Stop unused instances (dry run by default)
ec2_checker = EC2Checker(cloudwatch_utils)
stopped = ec2_checker.stop_unused_instances('us-east-1', dry_run=False)

# Delete unused volumes (dry run by default)
ebs_checker = EBSChecker()
deleted = ebs_checker.delete_unused_volumes('us-east-1', dry_run=False)

# Release unused EIPs (dry run by default)
eip_checker = EIPChecker()
released = eip_checker.release_unused_eips('us-east-1', dry_run=False)
```

## Reports

### JSON Report Format

```json
{
    "timestamp": "2024-01-15T10:30:00.000Z",
    "regions": {
        "us-east-1": {
            "ec2_instances": [...],
            "ebs_volumes": [...],
            "elastic_ips": [...]
        }
    },
    "summary": {
        "unused": 5,
        "underutilized": 3,
        "active": 12,
        "total_cost_savings": 127.50
    }
}
```

### CSV Report Format

| Region | Resource Type | Resource ID | Status | Reason | Estimated Monthly Cost ($) | Tags |
|--------|---------------|-------------|---------|---------|---------------------------|------|
| us-east-1 | EC2 Instance | i-1234567890abcdef0 | unused | Instance is stopped | 23.04 | Environment=test |
| us-east-1 | EBS Volume | vol-1234567890abcdef0 | unused | Volume is not attached | 5.00 | Backup=true |

## Best Practices

### Security

- Use IAM roles instead of hardcoded credentials
- Follow least privilege principle
- Store sensitive data in environment variables
- Enable CloudTrail for audit logging

### Performance

- Use multi-region scanning efficiently
- Implement API rate limiting
- Cache frequently accessed data
- Use pagination for large resource lists

### Monitoring

- Monitor application logs
- Set up CloudWatch alarms
- Track cost savings over time
- Regular review of thresholds

## Troubleshooting

### Common Issues

1. **AWS Credentials Error**:
   ```bash
   aws configure
   export AWS_PROFILE=your-profile
   ```

2. **Permission Denied**:
   - Verify IAM permissions
   - Check resource policies
   - Ensure role attachment

3. **Slack Notifications Not Working**:
   - Verify webhook URL
   - Check channel permissions
   - Test webhook manually

4. **CloudWatch Metrics Missing**:
   - Enable detailed monitoring
   - Check metric availability
   - Verify time range

### Debug Mode

Enable debug logging:

```bash
export LOG_LEVEL=DEBUG
python main.py
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Support

For issues and questions:
- Create an issue on GitHub
- Check the troubleshooting section
- Review AWS documentation

## Changelog

### v1.0.0
- Initial release
- EC2, EBS, and EIP analysis
- Slack notifications
- Multi-region support
- Automated cleanup capabilities
