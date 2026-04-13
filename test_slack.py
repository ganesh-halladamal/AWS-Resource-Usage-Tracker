#!/usr/bin/env python3
"""
Test script for Slack integration.
"""

import os
import sys
from slack_notifier import SlackNotifier


def test_slack_connection():
    """Test Slack webhook connection."""
    print("Testing Slack connection...")
    
    notifier = SlackNotifier()
    
    if not notifier._is_configured():
        print("ERROR: Slack webhook URL not configured!")
        print("Please set SLACK_WEBHOOK_URL environment variable")
        return False
    
    try:
        success = notifier.test_connection()
        if success:
            print("SUCCESS: Slack connection test passed!")
            return True
        else:
            print("ERROR: Slack connection test failed!")
            return False
    except Exception as e:
        print(f"ERROR: Unexpected error during Slack test: {str(e)}")
        return False


def test_sample_alert():
    """Send a sample alert to Slack."""
    print("Sending sample alert to Slack...")
    
    notifier = SlackNotifier()
    
    # Create sample findings
    sample_findings = {
        'timestamp': '2024-01-15T10:30:00.000Z',
        'regions': {
            'us-east-1': {
                'ec2_instances': [
                    {
                        'resource_id': 'i-1234567890abcdef0',
                        'resource_type': 'ec2_instance',
                        'region': 'us-east-1',
                        'instance_type': 't2.micro',
                        'state': 'stopped',
                        'tags': {'Environment': 'test'},
                        'status': 'unused',
                        'reason': 'Instance is stopped',
                        'estimated_monthly_cost': 10.32
                    }
                ],
                'ebs_volumes': [
                    {
                        'resource_id': 'vol-1234567890abcdef0',
                        'resource_type': 'ebs_volume',
                        'region': 'us-east-1',
                        'volume_type': 'gp2',
                        'size_gb': 10,
                        'state': 'available',
                        'tags': {},
                        'status': 'unused',
                        'reason': 'Volume is not attached to any instance',
                        'estimated_monthly_cost': 1.00
                    }
                ],
                'elastic_ips': [
                    {
                        'resource_id': 'eipalloc-1234567890abcdef0',
                        'resource_type': 'elastic_ip',
                        'region': 'us-east-1',
                        'public_ip': '1.2.3.4',
                        'domain': 'vpc',
                        'tags': {},
                        'status': 'unused',
                        'reason': 'Elastic IP is not associated with any resource',
                        'estimated_monthly_cost': 3.60
                    }
                ]
            }
        },
        'summary': {
            'unused': 3,
            'underutilized': 0,
            'active': 0,
            'total_cost_savings': 14.92
        }
    }
    
    try:
        success = notifier.send_alert(sample_findings)
        if success:
            print("SUCCESS: Sample alert sent to Slack!")
            return True
        else:
            print("ERROR: Failed to send sample alert to Slack!")
            return False
    except Exception as e:
        print(f"ERROR: Unexpected error sending sample alert: {str(e)}")
        return False


def main():
    """Main test function."""
    print("AWS Resource Usage Tracker - Slack Integration Test")
    print("=" * 50)
    
    # Test connection
    if not test_slack_connection():
        sys.exit(1)
    
    print()
    
    # Test sample alert
    if not test_sample_alert():
        sys.exit(1)
    
    print()
    print("All Slack tests completed successfully!")


if __name__ == '__main__':
    main()
